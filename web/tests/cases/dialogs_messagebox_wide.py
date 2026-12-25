from PySide6.QtWidgets import QCheckBox, QMessageBox


def build():
    box = QMessageBox(QMessageBox.Information, "XYplane", "This is a long line of text that should wrap at the soft "
                      "limit of the message box because it is much wider than five hundred pixels in total width, "
                      "with no break that the box can use except between the words.", QMessageBox.Ok)
    box._check = QCheckBox("Do not ask again")
    box.setCheckBox(box._check)
    return box

