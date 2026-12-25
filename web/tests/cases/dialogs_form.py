from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox,
                               QVBoxLayout)


def build():
    dialog = QDialog()
    dialog.setWindowTitle("Settings")
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    form.addRow("Name", QLineEdit("Book1"))
    form.addRow("Rows", QSpinBox())
    combo = QComboBox()
    combo.addItems(["Comma", "Tab", "Semicolon"])
    form.addRow("Separator", combo)
    layout.addLayout(form)
    layout.addWidget(QLabel("Changes apply to the next import."))
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Import")
    layout.addWidget(buttons)
    return dialog
