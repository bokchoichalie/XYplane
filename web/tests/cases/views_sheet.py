from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyledItemDelegate, QTableView, QVBoxLayout, QWidget

from xyplane.ui import theme

SIZE = (480, 300)

STYLE = f"""
QTableView {{
    border: 0;
    gridline-color: {theme.LINE2};
    background: {theme.WORK};
    selection-background-color: {theme.ACCENT_BG};
    selection-color: {theme.INK};
}}
QHeaderView::section:vertical {{
    background: {theme.PANEL};
    color: {theme.TEXT2};
    border: 0;
    border-right: 1px solid {theme.LINE2};
    border-bottom: 1px solid {theme.LINE2};
    padding: 0 8px;
}}
QHeaderView::section:horizontal {{
    background: {theme.PANEL};
    color: {theme.TEXT2};
    border: 0;
    border-right: 1px solid {theme.LINE2};
    border-bottom: 1px solid {theme.LINE2};
    padding: 0 8px;
}}
QTableCornerButton::section {{
    background: {theme.PANEL};
    border: 0;
    border-right: 1px solid {theme.LINE2};
    border-bottom: 1px solid {theme.LINE2};
}}
"""


class Model(QAbstractTableModel):
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 40

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 8

    def data(self, index, role=Qt.DisplayRole):
        if role in (Qt.DisplayRole, Qt.EditRole):
            return f"{index.row() * 1.5:g}" if index.column() else f"r{index.row() + 1}"
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return chr(65 + section) if orientation == Qt.Horizontal else str(section + 1)
        return None

    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable


def build():
    root = QWidget()
    root.setObjectName("root")
    layout = QVBoxLayout(root)
    layout.setContentsMargins(0, 0, 0, 0)
    view = QTableView()
    view.setObjectName("grid")
    view.setStyleSheet(STYLE)
    view.setModel(Model())
    view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)
    view.horizontalHeader().setDefaultSectionSize(96)
    view.horizontalHeader().setFixedHeight(28)
    view.verticalHeader().setDefaultSectionSize(24)
    view.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
    view.verticalHeader().setFixedWidth(40)
    layout.addWidget(view)
    model = view.model()
    view.selectionModel().select(QItemSelection(model.index(1, 1), model.index(3, 2)),
                                 QItemSelectionModel.ClearAndSelect)
    view.selectionModel().setCurrentIndex(model.index(3, 2), QItemSelectionModel.NoUpdate)
    return root
