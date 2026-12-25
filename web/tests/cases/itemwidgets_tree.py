from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

SIZE = (240, 300)


def build():
    tree = QTreeWidget()
    tree.setObjectName("project")
    tree.setHeaderHidden(True)
    tree.setIndentation(8)
    tree.setIconSize(QSize(16, 16))
    tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
    for number in range(2):
        folder = QTreeWidgetItem(["Folder %d" % number])
        tree.addTopLevelItem(folder)
        for child in range(3):
            QTreeWidgetItem(folder, ["Graph %d.%d" % (number, child)])
        folder.setExpanded(number == 0)
    tree.setCurrentItem(tree.topLevelItem(0).child(1))
    tree.setFixedSize(*SIZE)
    return tree
