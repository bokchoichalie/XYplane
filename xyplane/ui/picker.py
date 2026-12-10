"""The graph picker: a non-modal panel with a tile for each graph type, grouped in categories.
Tiles that cannot be drawn from the selected columns are dimmed and say why."""

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QScrollArea,
    QToolButton, QVBoxLayout, QWidget,
)

from xyplane import plot
from xyplane.model import Graph
from xyplane.plot import settings as st
from xyplane.plot import statistical
from xyplane.ui import theme

PLOT48_DIR = theme.ROOT / "icons" / "plot48"
COLUMNS = 5
RECENT_MAX = 6
CATEGORIES = ("2D", "Multi-axis & Panels", "Statistics & Quality", "Contour & 3D", "Special Coordinates")
PREVIEW_HINT = "Hover a graph type to preview it with the selected data."
PREVIEW_SIZE = QSize(236, 170)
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
    _t("PCA Loadings", "Vector", "Statistics & Quality", "pca-loadings", plot_id="PCA_Loadings"),
    _t("PCA Biplot", "Vector", "Statistics & Quality", "biplot", plot_id="Biplot"),
    _t("Scree Plot", "Line_and_Symbol", "Statistics & Quality", "pca-scree", plot_id="Scree"),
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


class PlotTile(QWidget):
    def __init__(self, ptype, reason, on_click, on_hover=None, *, width=88, caption="", parent=None):
        super().__init__(parent)
        self.ptype, self.reason = ptype, reason
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.tile = QToolButton(self)
        self.tile.setFixedSize(width, 88 if width < 88 else 76)
        self.tile.setEnabled(not reason)
        self.tile.setAccessibleName(ptype.label)
        self.tile.setFocusPolicy(Qt.StrongFocus)
        self.tile.clicked.connect(lambda: on_click(ptype))
        tile_layout = QVBoxLayout(self.tile)
        tile_layout.setContentsMargins(4, 6, 4, 6)
        tile_layout.setSpacing(4)
        picture = QLabel(self.tile)
        picture.setPixmap(icon_for(ptype).pixmap(32, 32, QIcon.Disabled if reason else QIcon.Normal))
        picture.setAttribute(Qt.WA_TransparentForMouseEvents)
        name = QLabel(ptype.label, self.tile)
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        name.setStyleSheet(f"font-size: 11px; color: {theme.DISABLED if reason else theme.INK};")
        tile_layout.addWidget(picture, 0, Qt.AlignHCenter)
        tile_layout.addWidget(name, 1)
        self.tile.setStyleSheet(
            f"QToolButton {{ border: 1px solid {theme.LINE}; border-radius: 6px; background: #FFFFFF; font-size: 11px; }}"
            f"QToolButton:hover {{ border-color: {theme.ACCENT}; background: {theme.ACCENT_BG}; }}"
            f"QToolButton:disabled {{ color: {theme.DISABLED}; background: {theme.PANEL}; }}")
        self.tile.installEventFilter(self)
        self._on_hover = on_hover
        layout.addWidget(self.tile, 0, Qt.AlignHCenter)
        self.note = QLabel(reason or caption, self)
        self.note.setObjectName("EmptyHint")
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.note.setStyleSheet("font-size: 10px;")
        self.note.setFixedWidth(self.tile.width())
        layout.addWidget(self.note, 0, Qt.AlignHCenter)
        self.note.setVisible(bool(reason or caption))
        if reason:
            self.tile.setToolTip(reason)

    def eventFilter(self, obj, event):
        if self._on_hover is not None and obj is self.tile and event.type() in (event.Type.Enter, event.Type.FocusIn):
            self._on_hover(self.ptype)
        return super().eventFilter(obj, event)


class PlotPicker(QDialog):
    """Non-modal graph picker. `selection` is (book, sheet, columns) or None; `on_pick(ptype)` runs on a click."""

    def __init__(self, selection, on_pick: Callable, parent=None, graphs=()):
        super().__init__(parent)
        self.setWindowTitle("Plot")
        self.setModal(False)
        self.resize(956, 660)
        self.selection = selection
        self._on_pick = on_pick
        self.cells = {}
        self.selected_type = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(12)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search plot types")
        self.search.setAccessibleName("Search plot types")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        top.addWidget(self.search)
        self.summary = QLabel(self._summary_text())
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        top.addWidget(self.summary, 1)
        outer.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)

        self.categories = QListWidget()
        self.categories.setAccessibleName("Plot categories")
        self.categories.addItems(("Recent", *CATEGORIES))
        self.categories.setFixedWidth(172)
        for row in range(self.categories.count()):
            self.categories.item(row).setSizeHint(QSize(0, 32))
        self.categories.setCurrentRow(0 if recent else 1)
        body.addWidget(self.categories)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setMinimumWidth(COLUMNS * 88 + (COLUMNS - 1) * 6 + 18)
        host = QWidget()
        self._host_layout = QVBoxLayout(host)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(host)
        body.addWidget(self.scroll, 1)

        preview_panel = QWidget()
        preview_panel.setFixedWidth(252)
        preview_panel.setStyleSheet(f"QWidget#PlotPreview {{ border-left: 1px solid {theme.LINE}; }}")
        preview_panel.setObjectName("PlotPreview")
        side = QVBoxLayout(preview_panel)
        side.setContentsMargins(12, 0, 0, 0)
        side.setSpacing(8)
        self.preview_title = QLabel("Preview")
        self.preview_title.setObjectName("PanelTitle")
        side.addWidget(self.preview_title)
        self.preview = QLabel(PREVIEW_HINT)
        self.preview.setObjectName("EmptyHint")
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(PREVIEW_SIZE + QSize(2, 2))
        self.preview.setStyleSheet(f"background: #FFFFFF; border: 1px solid {theme.LINE2};")
        side.addWidget(self.preview)
        map_title = QLabel("Column mapping")
        map_title.setObjectName("PanelTitle")
        side.addWidget(map_title)
        self.mapping_label = QLabel()
        self.mapping_label.setObjectName("EmptyHint")
        self.mapping_label.setWordWrap(True)
        side.addWidget(self.mapping_label)
        side.addStretch(1)
        body.addWidget(preview_panel)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 4, 0, 0)
        footer.setSpacing(8)
        footer.addWidget(QLabel("Plot into"))
        self.target_combo = QComboBox()
        self.target_combo.setAccessibleName("Plot into")
        self.target_combo.setMinimumWidth(180)
        footer.addWidget(self.target_combo)
        footer.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.close)
        self.plot_button = QPushButton("Plot")
        self.plot_button.setStyleSheet(
            f"QPushButton {{ background: {theme.ACCENT}; color: #FFFFFF; border: 1px solid {theme.ACCENT};"
            f" border-radius: 4px; padding: 5px 16px; font-weight: 600; }}"
            f"QPushButton:disabled {{ background: {theme.PANEL}; color: {theme.DISABLED}; border-color: {theme.LINE}; }}"
        )
        self.plot_button.clicked.connect(self._plot_selected)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.plot_button)
        outer.addLayout(footer)

        self.set_graphs(graphs)
        self._update_mapping()
        self.categories.itemSelectionChanged.connect(self._category_changed)
        self.categories.itemClicked.connect(lambda _: self.search.clear())
        self.search.textChanged.connect(self.populate)
        self.populate()

    def _columns(self):
        return self.selection[2] if self.selection else []

    def _summary_text(self):
        if not self.selection or not self.selection[2]:
            return "No columns selected. Select columns in a sheet, then open the picker."
        book, sheet, cols = self.selection
        parts = ", ".join(f"{c.name} ({c.role})" for c in cols)
        return f"{book.name} / {sheet.name}: {parts}"

    def _update_mapping(self):
        cols = self._columns()
        if not cols:
            self.mapping_label.setText("Select columns in a sheet to map X, Y, YErr, or Z.")
            return
        by_role = {}
        for c in cols:
            by_role.setdefault(c.role, []).append(c.name)
        lines = []
        if "X" in by_role:
            lines.append(f"X: {by_role['X'][0]}")
        else:
            lines.append("X: Row number")
        if "Y" in by_role:
            lines.append(f"Y: {', '.join(by_role['Y'])}")
        for role in ("YErr", "Z", "Label"):
            if role in by_role:
                lines.append(f"{role}: {', '.join(by_role[role])}")
        self.mapping_label.setText("\n".join(lines))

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
        self.selection = selection
        self.summary.setText(self._summary_text())
        self._update_mapping()
        self.populate()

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
        query = self.search.text().casefold().split()
        if query:
            self._category("Search results",
                           [t for t in PLOT_TYPES if all(word in t.label.casefold() for word in query)],
                           "No matching plot types.")
        else:
            cat = self.categories.currentItem().text()
            if cat == "Recent":
                self._category(cat, [BY_ID[i] for i in recent if i in BY_ID], "Nothing plotted yet.")
            else:
                self._category(cat, [t for t in PLOT_TYPES if t.category == cat])
        self._host_layout.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)
        self.preview_title.setText("Preview")
        self.preview.setText(PREVIEW_HINT)
        cols = self._columns()
        first = next((c.ptype for c in self.cells.values() if not unavailable_reason(c.ptype, cols)), None)
        self.selected_type = first
        self.plot_button.setEnabled(first is not None)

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
        grid.setSpacing(6)
        for n, t in enumerate(types):
            cell = PlotTile(t, unavailable_reason(t, self._columns()), self._clicked, self._hovered, parent=grid_host)
            grid.addWidget(cell, n // COLUMNS, n % COLUMNS, Qt.AlignTop | Qt.AlignLeft)
            self.cells.setdefault((title, t.id), cell)
        grid.setColumnStretch(COLUMNS, 1)
        self._host_layout.addWidget(grid_host)

    def cell(self, ptype_id, category=None):
        return next(cell for (group, key), cell in self.cells.items()
                    if key == ptype_id and (category is None or group == category))

    def _clicked(self, ptype):
        if self._on_pick(ptype):
            self.close()

    def _plot_selected(self):
        if self.selected_type is not None and not unavailable_reason(self.selected_type, self._columns()):
            self._clicked(self.selected_type)

    def _hovered(self, ptype):
        self.preview_title.setText(ptype.label)
        reason = unavailable_reason(ptype, self._columns())
        if reason:
            self.plot_button.setEnabled(False)
            self.preview.setText(reason)
            return
        self.selected_type = ptype
        self.plot_button.setEnabled(True)
        book, sheet, cols = self.selection
        try:
            image = preview_image(book, sheet, cols, ptype.kind, PREVIEW_SIZE)
        except ValueError as error:
            self.preview.setText(str(error))
            return
        self.preview.setPixmap(QPixmap.fromImage(image))
