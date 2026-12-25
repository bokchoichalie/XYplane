from PySide6.QtGui import QActionGroup, QColor, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import QMenu


def _icon():
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#3A7CA5"))
    return QIcon(pixmap)


def build():
    menu = QMenu()
    group = QActionGroup(menu)
    one = menu.addAction("Radio on")
    one.setCheckable(True)
    group.addAction(one)
    one.setChecked(True)
    two = menu.addAction("Radio off")
    two.setCheckable(True)
    group.addAction(two)
    check = menu.addAction("Check on")
    check.setCheckable(True)
    check.setChecked(True)
    check.setShortcut(QKeySequence("Ctrl+K"))
    icon = menu.addAction(_icon(), "Icon item")
    icon.setShortcut(QKeySequence("Ctrl+Shift+B"))
    off = menu.addAction(_icon(), "Disabled icon")
    off.setEnabled(False)
    menu.addAction("&Mnemonic item")
    menu.addMenu("Submenu").addAction("x")
    menu.addMenu(_icon(), "Sub icon").addAction("x")
    menu.addSeparator()
    section = menu.addSection("Section")
    section.setEnabled(True)
    tab = menu.addAction("Tab text\tF2")
    tab.setEnabled(True)
    disabled = menu.addAction("Disabled check")
    disabled.setCheckable(True)
    disabled.setChecked(True)
    disabled.setEnabled(False)
    return menu
