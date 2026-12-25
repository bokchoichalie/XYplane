from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QListWidget, QListWidgetItem

SIZE = (260, 200)


def build():
    view = QListWidget()
    view.setObjectName("commands")
    view.setIconSize(QSize(16, 16))
    for number in range(4):
        item = QListWidgetItem("Command %d" % number)
        item.setSizeHint(QSize(0, 32))
        view.addItem(item)
    for number in range(3):
        item = QListWidgetItem("Check %d" % number)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if number == 1 else Qt.Unchecked)
        view.addItem(item)
    view.setCurrentRow(1)
    view.setFixedSize(*SIZE)
    return view
