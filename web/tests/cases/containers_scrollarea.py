from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

SIZE = (420, 300)


class Big(QWidget):
    def __init__(self, name, size):
        super().__init__()
        self.setObjectName(name)
        self._size = size
        self.resize(*size)

    def sizeHint(self):
        return QSize(*self._size)


def area(name, content, resizable=False, hpolicy=None, vpolicy=None, slim=False):
    scroll = QScrollArea()
    scroll.setObjectName(name)
    scroll.setWidgetResizable(resizable)
    if hpolicy is not None:
        scroll.setHorizontalScrollBarPolicy(hpolicy)
    if vpolicy is not None:
        scroll.setVerticalScrollBarPolicy(vpolicy)
    if slim:
        scroll.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical { width: 8px; background: transparent; margin: 0; border: 0; }"
            "QScrollBar::handle:vertical { background: #888; border-radius: 4px; min-height: 24px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; border: 0; }")
    scroll.setWidget(Big(name + "_c", content))
    return scroll


def build():
    window = QWidget()
    window.setObjectName("top")
    layout = QVBoxLayout(window)
    for scroll in (area("both", (1000, 1000)), area("tall", (150, 1000)), area("small", (100, 100)),
                   area("always", (100, 100), hpolicy=Qt.ScrollBarAlwaysOn, vpolicy=Qt.ScrollBarAlwaysOn),
                   area("fit", (100, 100), resizable=True), area("slim", (1000, 1000), slim=True),
                   area("off", (1000, 1000), hpolicy=Qt.ScrollBarAlwaysOff)):
        scroll.setMinimumHeight(60)
        layout.addWidget(scroll)
    return window
