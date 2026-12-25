from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

SIZE = (260, 200)


def build():
    tree = QTreeWidget()
    tree.setObjectName("series")
    tree.setColumnCount(2)
    tree.setHeaderHidden(True)
    tree.setIndentation(14)
    for number in range(3):
        top = QTreeWidgetItem(["Plot %d" % number, ""])
        top.setFlags(top.flags() | Qt.ItemIsUserCheckable)
        top.setCheckState(0, Qt.Checked if number != 1 else Qt.Unchecked)
        tree.addTopLevelItem(top)
        QTreeWidgetItem(top, ["Y%d" % number, "Sheet1"])
        top.setExpanded(True)
    tree.setFixedSize(*SIZE)
    return tree
