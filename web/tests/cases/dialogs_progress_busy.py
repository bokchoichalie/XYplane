from PySide6.QtWidgets import QProgressDialog


def build():
    dialog = QProgressDialog("Reading the file and building the preview", "Cancel", 0, 0)
    dialog.setWindowTitle("XYplane")
    dialog.setMinimumDuration(0)
    return dialog
