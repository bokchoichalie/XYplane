from PySide6.QtWidgets import QProgressDialog


def build():
    dialog = QProgressDialog("Working...", "Cancel", 0, 100)
    dialog.setValue(1)
    return dialog
