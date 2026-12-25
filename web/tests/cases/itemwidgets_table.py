from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem

SIZE = (320, 180)


def build():
    table = QTableWidget()
    table.setObjectName("preview")
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.verticalHeader().setDefaultSectionSize(22)
    table.setRowCount(5)
    table.setColumnCount(3)
    table.setHorizontalHeaderLabels(["A(X)", "B(Y)", "C(Y)"])
    for row in range(5):
        for column in range(3):
            table.setItem(row, column, QTableWidgetItem("%d.%d" % (row, column)))
    table.setFixedSize(*SIZE)
    return table
