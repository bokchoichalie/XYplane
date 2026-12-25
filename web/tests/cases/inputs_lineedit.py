from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout, QWidget

SIZE = (420, 360)
ICON = r"D:\XYplane\icons\ui24\Add_Data.svg"


def build():
    window = QWidget()
    window.setObjectName("top")
    outer = QVBoxLayout(window)
    form = QFormLayout()
    outer.addLayout(form)

    plain = QLineEdit()
    plain.setObjectName("plain")
    form.addRow("Plain", plain)

    field = QLineEdit("Sample text")
    field.setObjectName("KitField")
    field.setFixedHeight(26)
    form.addRow("Fixed", field)

    number = QLineEdit("12.5")
    number.setObjectName("number")
    number.setStyleSheet("QLineEdit#number { padding: 0 6px; border: 1px solid #999; }")
    number.setAlignment(Qt.AlignRight)
    form.addRow("Number", number)

    search = QLineEdit()
    search.setObjectName("search")
    search.setPlaceholderText("Search")
    search.addAction(QIcon(ICON), QLineEdit.LeadingPosition)
    search.setClearButtonEnabled(True)
    form.addRow("Search", search)

    typed = QLineEdit("abc")
    typed.setObjectName("typed")
    typed.setClearButtonEnabled(True)
    form.addRow("Clear", typed)

    secret = QLineEdit("secret")
    secret.setObjectName("secret")
    secret.setEchoMode(QLineEdit.Password)
    form.addRow("Password", secret)

    margins = QLineEdit("margins")
    margins.setObjectName("margins")
    margins.setTextMargins(3, 1, 5, 2)
    form.addRow("Margins", margins)

    readonly = QLineEdit("read only")
    readonly.setObjectName("readonly")
    readonly.setReadOnly(True)
    readonly.setEnabled(False)
    form.addRow("Disabled", readonly)
    outer.addStretch()
    return window

