from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QVBoxLayout, QWidget

import runpy
from pathlib import Path

_sheet = runpy.run_path(str(Path(__file__).with_name("views_sheet.py")))
Model, STYLE = _sheet["Model"], _sheet["STYLE"]

SIZE = (480, 300)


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
    view.horizontalHeader().setDefaultSectionSize(96)
    view.horizontalHeader().setFixedHeight(28)
    view.verticalHeader().setDefaultSectionSize(24)
    view.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
    view.verticalHeader().setFixedWidth(40)
    layout.addWidget(view)
    view.setCurrentIndex(view.model().index(2, 1))
    view.openPersistentEditor(view.model().index(2, 1))
    view.verticalScrollBar().setValue(1)
    view.horizontalScrollBar().setValue(30)
    return root
