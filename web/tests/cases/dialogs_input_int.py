from PySide6.QtWidgets import QInputDialog


def build():
    dialog = QInputDialog()
    dialog.setWindowTitle("Add center points")
    dialog.setLabelText("Number of center points")
    dialog.setInputMode(QInputDialog.IntInput)
    dialog.setIntRange(1, 100)
    dialog.setIntValue(1)
    return dialog
