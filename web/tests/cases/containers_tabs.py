from PySide6.QtCore import QSize
from PySide6.QtWidgets import QTabWidget, QWidget

SIZE = (480, 320)


class Page(QWidget):
    def __init__(self, name, hint=(120, 90)):
        super().__init__()
        self.setObjectName(name)
        self._hint = hint

    def sizeHint(self):
        return QSize(*self._hint)


def build():
    tabs = QTabWidget()
    tabs.setObjectName("tabs")
    tabs.addTab(Page("p1"), "General")
    tabs.addTab(Page("p2", (200, 150)), "Data")
    tabs.addTab(Page("p3"), "Appearance of plots")
    return tabs
