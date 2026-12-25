from PySide6.QtCore import QSize
from PySide6.QtWidgets import QTabBar, QTabWidget, QVBoxLayout, QWidget

SIZE = (560, 260)


class Page(QWidget):
    def __init__(self, name, hint=(120, 40)):
        super().__init__()
        self.setObjectName(name)
        self._hint = hint

    def sizeHint(self):
        return QSize(*self._hint)


def build():
    host = QWidget()
    host.setObjectName("top")
    layout = QVBoxLayout(host)
    editor = QTabWidget()
    editor.setObjectName("EditorTabs")
    editor.setMovable(True)
    editor.setTabsClosable(True)
    editor.tabBar().setDrawBase(False)
    for text in ("Book1", "Graph1", "Notes"):
        editor.addTab(Page("e" + text), text)
    editor.setCurrentIndex(1)
    layout.addWidget(editor)
    bar = QTabBar()
    bar.setObjectName("lone")
    for text in ("One", "Two", "Three"):
        bar.addTab(text)
    bar.setCurrentIndex(2)
    layout.addWidget(bar)
    return host
