from PySide6.QtCore import QSize
from PySide6.QtWidgets import QStatusBar, QVBoxLayout, QWidget

SIZE = (640, 120)


class Box(QWidget):
    def __init__(self, name, hint=(80, 30)):
        super().__init__()
        self.setObjectName(name)
        self._hint = hint

    def sizeHint(self):
        return QSize(*self._hint)


def build():
    window = QWidget()
    window.setObjectName("top")
    layout = QVBoxLayout(window)
    layout.addStretch()
    bar = QStatusBar()
    bar.setSizeGripEnabled(False)
    bar.addWidget(Box("s1", (70, 18)))
    bar.addWidget(Box("s2", (50, 18)), 1)
    bar.addPermanentWidget(Box("p1", (60, 18)))
    layout.addWidget(bar)
    plain = QStatusBar()
    plain.setSizeGripEnabled(False)
    layout.addWidget(plain)
    return window
