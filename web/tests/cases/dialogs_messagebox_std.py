from PySide6.QtWidgets import QMessageBox


def build():
    return QMessageBox(QMessageBox.Question, "XYplane", "Save changes to the project first?",
                       QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
