"""The graph picker: a non-modal panel with a tile for each graph type, grouped in categories.
Tiles that cannot be drawn from the selected columns are dimmed and say why."""

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

from xyplane import plot
from xyplane.model import Graph
from xyplane.plot import settings as st
from xyplane.plot import statistical
from xyplane.ui import theme

PLOT48_DIR = theme.ROOT / "icons" / "plot48"
COLUMNS = 4
RECENT_MAX = 6
CATEGORIES = ("2D", "Multi-axis & Panels", "Statistics & Quality", "Contour & 3D", "Special Coordinates")
recent = []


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
        return self.kind is not None


def _t(label, icon, category, kind=None, needs="", plot_id=None):
    return PlotType(plot_id or icon, label, icon, category, kind, needs)


PLOT_TYPES = (
    _t("Line", "Line", "2D", "line", "y"),
    _t("Scatter", "Scatter", "2D", "scatter", "y"),
    _t("Line + Symbol", "Line_and_Symbol", "2D", "line+symbol", "y"),
    _t("Line Series", "Line_Series", "2D", None, "label"),
    _t("Drop Lines", "Drop_Lines", "2D", None, "y"),
    _t("Area", "Area", "2D", "area", "y"),
    _t("Fill Between", "Fill_Between", "2D", None, "y2"),
    _t("Column", "Column", "2D", "column", "y"),
    _t("Grouped Columns", "Grouped_Columns", "2D", None, "y2"),
    _t("Floating Column", "Floating_Column", "2D", None, "y2"),
    _t("Double Y", "Double_Y", "Multi-axis & Panels", None, "y2"),
    _t("Multiple Y Axes", "Multiple_Y_Axes", "Multi-axis & Panels", None, "y3"),
    _t("Panels", "Panels", "Multi-axis & Panels", None, "y2"),
    _t("Stacked Panels", "Stacked_Panels", "Multi-axis & Panels", None, "y2"),
    _t("Offset Lines", "Offset_Lines", "Multi-axis & Panels", None, "y2"),
    _t("Waterfall", "Waterfall", "Multi-axis & Panels", None, "y2"),
    _t("Box", "Box", "Statistics & Quality", None, "y"),
    _t("Grouped Box", "Grouped_Box", "Statistics & Quality", None, "label"),
    _t("Violin", "Violin", "Statistics & Quality", None, "y"),
    _t("Histogram", "Histogram", "Statistics & Quality", None, "y"),
    _t("Strip", "Strip", "Statistics & Quality", None, "y"),
    _t("Interval Plot", "Interval_Plot", "Statistics & Quality", None, "y"),
    _t("Pareto", "Pareto", "Statistics & Quality", "pareto"),
    _t("Effects Pareto", "Pareto", "Statistics & Quality", "effects-pareto", plot_id="Effects_Pareto"),
    _t("Control Chart", "Control_Chart", "Statistics & Quality", None, "y"),
    _t("Weibull Plot", "Probability_Plot", "Statistics & Quality", "probability"),
    _t("Q-Q Plot", "Q-Q_Plot", "Statistics & Quality", None, "y"),
    _t("2D Kernel Density", "2D_Kernel_Density", "Statistics & Quality", None, "y2"),
    _t("Marginal Plot", "Marginal_Plot", "Statistics & Quality", None, "y"),
    _t("Scatter Matrix", "Scatter_Matrix", "Statistics & Quality", "scatter-matrix"),
    _t("PCA Scores", "Scatter", "Statistics & Quality", "pca-scores", plot_id="PCA_Scores"),
    _t("PCA Biplot", "Vector", "Statistics & Quality", "biplot", plot_id="Biplot"),
    _t("Dendrogram", "Line", "Statistics & Quality", "dendrogram", plot_id="Dendrogram"),
    _t("Main Effects", "Line_and_Symbol", "Statistics & Quality", "main-effects", plot_id="Main_Effects"),
    _t("Interaction", "Line_Series", "Statistics & Quality", "interaction", plot_id="Interaction"),
    _t("Response Surface", "3D_Surface", "Statistics & Quality", "surface", plot_id="Response_Surface"),
    _t("Parallel Plot", "Parallel_Plot", "Statistics & Quality", None, "num3"),
    _t("Contour", "Contour", "Contour & 3D", "contour"),
    _t("Heatmap", "Heatmap", "Contour & 3D", None, "z"),
    _t("3D Surface", "3D_Surface", "Contour & 3D", "surface"),
    _t("3D Scatter", "3D_Scatter", "Contour & 3D", None, "z"),
    _t("3D Bars", "3D_Bars", "Contour & 3D", None, "z"),
    _t("3D Trajectory", "3D_Trajectory", "Contour & 3D", None, "z"),
    _t("3D Vector", "3D_Vector", "Contour & 3D", None, "z"),
    _t("3D Waterfall", "3D_Waterfall", "Contour & 3D", None, "z"),
    _t("Polar", "Polar", "Special Coordinates", None, "y"),
    _t("Polar Contour", "Polar_Contour", "Special Coordinates", None, "z"),
    _t("Smith Chart", "Smith_Chart", "Special Coordinates", None, "y2"),
    _t("Ternary", "Ternary", "Special Coordinates", None, "num3"),
    _t("Ternary Contour", "Ternary_Contour", "Special Coordinates", None, "z"),
    _t("Vector", "Vector", "Special Coordinates", None, "y2"),
)
BY_ID = {t.id: t for t in PLOT_TYPES}

_NEED_TEXT = {"y": "Needs a Y column.", "y2": "Needs two Y columns.", "y3": "Needs three Y columns.",
              "z": "Needs a Z column.", "label": "Needs a Label column.", "num3": "Needs three numeric columns."}


def unavailable_reason(ptype, columns):
    """Why the type cannot be drawn from these columns, or '' when it can."""
    cols = columns or []
    if ptype.kind in statistical.PLOT_KINDS:
        if not cols:
            return "Select columns in a sheet first."
        return "" if statistical.selected_inputs(ptype.kind, cols) else statistical.NEEDS[ptype.kind]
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
    return QIcon(str(PLOT48_DIR / f"{ptype.icon}.svg"))


def remember(ptype_id):
    if ptype_id in recent:
        recent.remove(ptype_id)
    recent.insert(0, ptype_id)
    del recent[RECENT_MAX:]


def preview_image(book, sheet, columns, kind, size=QSize(300, 225), project=None):
    """The graph drawn from the selected columns, for the picker preview."""
    from xyplane.model import Folder, Project
    graph = Graph("preview", plot_settings(book, sheet, columns, kind))
    proj = project or Project(Folder("Project", [book]))
    image = QImage(size, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    try:
        plot.render(graph, proj, p, QRectF(0, 0, size.width(), size.height()))
    finally:
        p.end()
    return image


def plot_settings(book, sheet, columns, kind):
    if kind in statistical.PLOT_KINDS:
        settings = statistical.settings_for(kind, columns)
        if kind not in ("interaction", "probability", "effects-pareto"):
            settings["legend"] = {"show": False}
        return settings
    return {"series": st.make_series(book, sheet, columns, kind), "layers": [{}]}


class _Cell(QWidget):
    def __init__(self, ptype, reason, on_click, on_hover):
        super().__init__()
        self.ptype, self.reason = ptype, reason
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)
        self.tile = QToolButton()
        self.tile.setIcon(icon_for(ptype))
        self.tile.setIconSize(QSize(48, 48))
        self.tile.setText(ptype.label)
        self.tile.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.tile.setFixedSize(92, 82)
        self.tile.setEnabled(not reason)
        self.tile.setAccessibleName(ptype.label)
        self.tile.clicked.connect(lambda: on_click(ptype))
        self.tile.setStyleSheet(
            f"QToolButton {{ border: 1px solid {theme.LINE}; border-radius: 6px; background: #FFFFFF; font-size: 11px; }}"
            f"QToolButton:hover {{ border-color: {theme.ACCENT}; background: {theme.ACCENT_BG}; }}"
            f"QToolButton:disabled {{ color: {theme.DISABLED}; background: {theme.PANEL}; }}")
        self.tile.installEventFilter(self)
        self._on_hover = on_hover
        layout.addWidget(self.tile, 0, Qt.AlignHCenter)
        self.note = QLabel(reason)
        self.note.setObjectName("EmptyHint")
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.note.setStyleSheet("font-size: 10px;")
        self.note.setFixedWidth(92)
        self.note.setVisible(bool(reason))
        layout.addWidget(self.note, 0, Qt.AlignHCenter)
        if reason:
            self.tile.setToolTip(reason)

    def eventFilter(self, obj, event):
        if obj is self.tile and event.type() == event.Type.Enter and not self.reason:
            self._on_hover(self.ptype)
        return super().eventFilter(obj, event)


class PlotPicker(QDialog):
    """Non-modal graph picker. `selection` is (book, sheet, columns) or None; `on_pick(ptype)` runs on a click."""

    def __init__(self, selection, on_pick: Callable, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Plot")
        self.setModal(False)
        self.resize(760, 560)
        self.selection = selection
        self._on_pick = on_pick
        self.cells = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)
        self.summary = QLabel(self._summary_text())
        self.summary.setWordWrap(True)
        outer.addWidget(self.summary)

        body = QHBoxLayout()
        outer.addLayout(body, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget()
        self._host_layout = QVBoxLayout(host)
        self._host_layout.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(host)
        body.addWidget(scroll, 1)

        side = QVBoxLayout()
        self.preview = QLabel("Hover a graph type to preview it with the selected data.")
        self.preview.setObjectName("EmptyHint")
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(300, 225)
        self.preview.setStyleSheet(f"background: #FFFFFF; border: 1px solid {theme.LINE2};")
        side.addWidget(self.preview)
        side.addStretch(1)
        body.addLayout(side)
        self.populate()

    def _columns(self):
        return self.selection[2] if self.selection else []

    def _summary_text(self):
        if not self.selection or not self.selection[2]:
            return "No columns selected. Select columns in a sheet, then open the picker."
        book, sheet, cols = self.selection
        parts = ", ".join(f"{c.name} ({c.role})" for c in cols)
        return f"{book.name} / {sheet.name}: {parts}"

    def set_selection(self, selection):
        self.selection = selection
        self.summary.setText(self._summary_text())
        self.populate()

    def populate(self):
        while self._host_layout.count():
            item = self._host_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cells = {}
        self._category("Recent", [BY_ID[i] for i in recent if i in BY_ID], "Nothing plotted yet.")
        for cat in CATEGORIES:
            self._category(cat, [t for t in PLOT_TYPES if t.category == cat])
        self._host_layout.addStretch(1)

    def _category(self, title, types, empty=""):
        head = QLabel(title)
        head.setStyleSheet(f"font-weight: 600; color: {theme.TEXT2}; padding-top: 6px;")
        self._host_layout.addWidget(head)
        if not types:
            hint = QLabel(empty)
            hint.setObjectName("EmptyHint")
            self._host_layout.addWidget(hint)
            return
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for n, t in enumerate(types):
            cell = _Cell(t, unavailable_reason(t, self._columns()), self._clicked, self._hovered)
            grid.addWidget(cell, n // COLUMNS, n % COLUMNS, Qt.AlignTop | Qt.AlignLeft)
            self.cells.setdefault((title, t.id), cell)
        grid.setColumnStretch(COLUMNS, 1)
        self._host_layout.addWidget(grid_host)

    def cell(self, ptype_id, category=None):
        category = category or BY_ID[ptype_id].category
        return self.cells[(category, ptype_id)]

    def _clicked(self, ptype):
        remember(ptype.id)
        self._on_pick(ptype)
        self.close()

    def _hovered(self, ptype):
        if not self.selection or not ptype.kind:
            return
        book, sheet, cols = self.selection
        try:
            image = preview_image(book, sheet, cols, ptype.kind)
        except ValueError:
            return
        self.preview.setPixmap(QPixmap.fromImage(image))
