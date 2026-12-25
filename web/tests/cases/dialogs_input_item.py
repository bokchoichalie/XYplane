from PySide6.QtWidgets import QInputDialog


def build():
    dialog = QInputDialog()
    dialog.setWindowTitle("Add Data to Graph")
    dialog.setLabelText("Graph")
    dialog.setComboBoxItems(["Graph1", "Graph2", "Graph3"])
    dialog.setComboBoxEditable(False)
    return dialog
