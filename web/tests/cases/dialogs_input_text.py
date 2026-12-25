from PySide6.QtWidgets import QInputDialog


def build():
    dialog = QInputDialog()
    dialog.setWindowTitle("Create formula column")
    dialog.setLabelText("Column name")
    dialog.setTextValue("abc")
    return dialog
