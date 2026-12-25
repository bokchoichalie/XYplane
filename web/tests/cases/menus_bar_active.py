import runpy
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMenuBar

SIZE = (900, 30)


def build():
    row = runpy.run_path(str(Path(__file__).with_name("menus_bar.py")))["build"]()
    bar = row.findChild(QMenuBar)
    QTimer.singleShot(0, lambda: bar.setActiveAction(bar.actions()[1]))
    return row
