from PySide6.QtWidgets import QMessageBox


def build():
    box = QMessageBox(QMessageBox.Warning, "XYplane", "Delete Book1?", QMessageBox.NoButton)
    box.setInformativeText("These graphs read data from it:\nGraph1: Book1 A to B\nGraph2: Book1 A to C\n"
                           "They keep their last plot.")
    box.addButton("Delete", QMessageBox.DestructiveRole)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel)
    return box
