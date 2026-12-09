from pathlib import Path

from PySide6 import QtSvg  # noqa: F401  Loads Qt6Svg.dll first; the SVG icon plugin cannot find it on its own.
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication

APP_NAME = "XYplane"
ROOT = Path(__file__).resolve().parent.parent.parent
UI_ICON_DIR = ROOT / "icons" / "ui24"

INK = "#0B2242"
TEXT2 = "#3B5578"
TEXT3 = "#5D7896"
ACCENT = "#0992AA"
ACCENT_BG = "#E3F4F6"
ORANGE = "#FF6D1A"
ORANGE_BG = "#FFF1E8"
PANEL = "#F8FAFD"
WORK = "#FFFFFF"
LINE = "#DDE6F0"
LINE2 = "#CBD8E6"
DISABLED = "#8A9BB2"
ERROR = "#B42318"

TIP_BG = "#E8F8F4"
TIP_BORDER = "#9ADCCF"
TIP_TEXT = "#0B2242"

_icons = {}


def icon(name):
    """Return the ui24 icon whose file is `<name>.svg`. An unknown name gives an empty icon."""
    if name not in _icons:
        path = UI_ICON_DIR / f"{name}.svg"
        _icons[name] = QIcon(str(path)) if path.is_file() else QIcon()
    return _icons[name]


_STYLESHEET = """
QWidget {
    color: %(ink)s;
}
QMainWindow, QDialog {
    background: %(panel)s;
}
QToolTip {
    background: %(tip_bg)s;
    color: %(tip_text)s;
    border: 1px solid %(tip_border)s;
    padding: 5px 8px;
}

QWidget#MenuRow {
    background: %(work)s;
    border-bottom: 1px solid %(line)s;
}
QMenuBar {
    background: transparent;
    spacing: 2px;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background: %(accent_bg)s;
}
QMenu {
    background: %(work)s;
    border: 1px solid %(line2)s;
    padding: 4px 0;
}
QMenu::item {
    padding: 5px 28px 5px 34px;
}
QMenu::item:selected {
    background: %(accent_bg)s;
    color: %(ink)s;
}
QMenu::item:disabled {
    color: %(disabled)s;
    background: transparent;
}
QMenu::icon {
    padding-left: 8px;
}
QMenu::separator {
    height: 1px;
    background: %(line)s;
    margin: 4px 0;
}

QPushButton#SearchButton {
    height: 22px;
    min-width: 260px;
    padding: 0 8px;
    text-align: left;
    border: 1px solid %(line2)s;
    border-radius: 4px;
    background: %(panel)s;
    color: %(text2)s;
}
QPushButton#SearchButton:hover {
    border-color: %(accent)s;
}

QToolBar {
    background: %(work)s;
    border: 0;
    border-bottom: 1px solid %(line)s;
    padding: 0 8px;
    spacing: 2px;
}
QToolBar::separator {
    width: 1px;
    background: %(line)s;
    margin: 12px 6px;
}
QToolButton {
    border: 0;
    border-radius: 4px;
    background: transparent;
}
QToolButton:hover {
    background: %(accent_bg)s;
}
QToolButton:pressed {
    background: #CDEAEE;
}
QToolButton:disabled {
    background: transparent;
}

QSplitter::handle:horizontal {
    background: transparent;
    border-left: 1px solid %(line)s;
}
QSplitter::handle:vertical {
    background: transparent;
    border-top: 1px solid %(line)s;
}

QWidget#Panel {
    background: %(panel)s;
}
QWidget#PanelHeader {
    background: %(panel)s;
    border-bottom: 1px solid %(line)s;
}
QLabel#PanelTitle {
    font-size: 11px;
    font-weight: 600;
    color: %(text2)s;
}
QLabel#EmptyHint {
    color: %(text3)s;
}
QToolButton#PanelButton {
    color: %(text2)s;
    font-size: 14px;
}

QTreeWidget {
    background: %(panel)s;
    border: 0;
    outline: 0;
}
QTreeWidget::item {
    height: 26px;
}
QTreeWidget::item:hover {
    background: %(panel)s;
}
QTreeWidget::item:selected {
    background: %(accent_bg)s;
    color: %(ink)s;
}

QStackedWidget#Center {
    background: %(work)s;
}
QTabWidget::pane {
    border: 0;
    border-top: 1px solid %(line)s;
    background: %(work)s;
}
QTabBar {
    background: %(panel)s;
}
QTabBar::tab {
    height: 30px;
    padding: 0 10px;
    margin-right: 2px;
    color: %(text2)s;
    border: 1px solid transparent;
    border-bottom: 0;
    border-radius: 4px;
}
QTabBar::tab:hover {
    background: #EEF2F8;
}
QTabBar::tab:selected {
    height: 31px;
    background: %(work)s;
    color: %(ink)s;
    font-weight: 600;
    border: 1px solid %(line)s;
    border-top: 2px solid %(accent)s;
    border-bottom: 0;
}

QStatusBar {
    background: %(work)s;
    border-top: 1px solid %(line)s;
    color: %(text2)s;
    font-size: 11px;
}
QStatusBar::item {
    border: 0;
}

QLineEdit, QListWidget {
    border: 1px solid %(line2)s;
    border-radius: 4px;
    background: %(work)s;
    selection-background-color: %(accent_bg)s;
    selection-color: %(ink)s;
}
QLineEdit {
    height: 26px;
    padding: 0 8px;
}
QLineEdit:focus {
    border-color: %(accent)s;
}
QListWidget::item {
    height: 28px;
    padding: 0 6px;
}
QListWidget::item:selected {
    background: %(accent_bg)s;
    color: %(ink)s;
}
QListWidget::item:disabled {
    color: %(disabled)s;
}
"""


def stylesheet():
    return _STYLESHEET % {
        "ink": INK, "text2": TEXT2, "text3": TEXT3, "accent": ACCENT, "accent_bg": ACCENT_BG,
        "panel": PANEL, "work": WORK, "line": LINE, "line2": LINE2, "disabled": DISABLED,
        "tip_bg": TIP_BG, "tip_border": TIP_BORDER, "tip_text": TIP_TEXT,
    }


def apply(app: QApplication):
    # Fusion draws the same everywhere; the native Windows style would follow the
    # system dark mode, and XYplane has one light theme only.
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in (
        (QPalette.Window, PANEL), (QPalette.WindowText, INK),
        (QPalette.Base, WORK), (QPalette.AlternateBase, PANEL),
        (QPalette.Text, INK), (QPalette.Button, WORK), (QPalette.ButtonText, INK),
        (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#FFFFFF"),
        (QPalette.ToolTipBase, TIP_BG), (QPalette.ToolTipText, TIP_TEXT),
        (QPalette.PlaceholderText, TEXT3),
    ):
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(DISABLED))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(DISABLED))
    app.setPalette(palette)
    font = QFont("Segoe UI Variable Text")
    font.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(stylesheet())
