from PySide6.QtWidgets import QInputDialog


def build():
    dialog = QInputDialog()
    dialog.setWindowTitle("Note")
    dialog.setLabelText("Text")
    dialog.setOption(QInputDialog.UsePlainTextEditForTextInput)
    dialog.setTextValue("hello\nworld")
    return dialog

