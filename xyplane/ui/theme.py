import sys
import tempfile
from pathlib import Path

from PySide6 import QtSvg  # noqa: F401  Loads Qt6Svg.dll first; the SVG icon plugin cannot find it on its own.
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPen, QPixmap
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
PANEL_HEAD = "#EDF2F8"
PANEL_EDGE = "#8696AC"  # the frame of the side columns and the line between two side panels
META_BG = "#EAF5F7"
SELECT_BG = "#C8E8EE"  # selected sheet cells: darker than META_BG, so a selection shows on the Title to F(x)= rows
WORK = "#FFFFFF"
LINE = "#DDE6F0"
LINE2 = "#CBD8E6"
DISABLED = "#8A9BB2"
ERROR = "#B42318"

TIP_BG = "#E8F8F4"
TIP_BORDER = "#9ADCCF"
TIP_TEXT = "#0B2242"

VIEW_BACKGROUND = "#E9EEF5"
OVERVIEW_ON_BG = "#FFE4CF"
OVERVIEW_ON_BORDER = "#FFB27A"

PANEL_TITLE_SPACING_PX = 0.44  # .04em of the 11 px title

_icons = {}
_assets = {}


def ui_font():
    """The interface font: the system font on macOS, where the Segoe families do not exist."""
    if sys.platform == "darwin":
        return QFontDatabase.systemFont(QFontDatabase.GeneralFont)
    font = QFont("Segoe UI Variable Text")
    font.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
    return font


def title_font(font):
    """`font` as a panel title: 11 px, semibold, .04em letter spacing. QSS has no letter spacing."""
    font = QFont(font)
    font.setPixelSize(11)
    font.setWeight(QFont.DemiBold)
    font.setLetterSpacing(QFont.AbsoluteSpacing, PANEL_TITLE_SPACING_PX)
    return font


def _asset(name):
    """Path (with forward slashes, as QSS wants) of a small image that QSS cannot draw by itself. The image is
    drawn on first use into the temp folder."""
    if name in _assets:
        return _assets[name]
    folder = Path(tempfile.gettempdir()) / "xyplane-ui"
    folder.mkdir(exist_ok=True)
    for ratio, suffix in ((1, ""), (2, "@2x")):
        pm = QPixmap(QSize(18, 18) * ratio)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(ratio, ratio)
        if name == "chevron_down":
            p.setPen(QPen(QColor(TEXT2), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(5.5, 7.5), QPointF(9, 11), QPointF(12.5, 7.5)])
        elif name == "check":
            p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(5, 9.3), QPointF(7.9, 12), QPointF(13, 6)])
        elif name == "close":
            font = QFont(QApplication.font())
            font.setPixelSize(14)
            p.setFont(font)
            p.setPen(QColor(TEXT2))
            p.drawText(QRectF(0, 0, 18, 18), Qt.AlignCenter, "×")
        p.end()
        pm.save(str(folder / f"{name}{suffix}.png"), "PNG")
    _assets[name] = (folder / f"{name}.png").as_posix()
    return _assets[name]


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
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 11px;
}

QWidget#MenuRow {
    background: %(work)s;
    border-bottom: 1px solid %(line)s;
}
QMenuBar {
    background: transparent;
    spacing: 2px;
}
QWidget#MenuRow QMenuBar {
    /* The bar lays its items from the top; this puts them in the middle of the 30 px row above its 1 px rule. */
    padding-top: 3px;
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
    border-bottom: 1px solid %(edge)s;
    /* Qt takes the largest padding of a tool bar for all four sides, so the 8 px side gap is set as contents
       margins in code; padding here would push the buttons down. */
    padding: 0;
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
    background: %(accent_bg)s;
}
QToolButton:disabled {
    background: transparent;
}
QToolButton[labeled="true"] {
    border: 1px solid %(line2)s;
    padding: 0 10px;
    font-weight: 600;
}
QToolButton[labeled="true"]:disabled {
    border-color: %(line)s;
}

QSplitter::handle:horizontal {
    background: transparent;
    border-left: 1px solid %(line)s;
}
QSplitter::handle:vertical {
    background: transparent;
    border-top: 1px solid %(line)s;
}
/* The toolbar and the status bar draw the top and bottom lines in the same color, so they are not doubled. */
QSplitter#RightSplit, QSplitter#SideSplit {
    border: 1px solid %(edge)s;
    border-top: 0;
    border-bottom: 0;
}
QSplitter#MainSplit::handle:horizontal {
    background: transparent;
    border: 0;
}
QSplitter#RightSplit::handle:vertical, QSplitter#SideSplit::handle:vertical {
    background: transparent;
    border: 0;
    border-bottom: 1px solid %(edge)s;
}

QWidget#Panel {
    background: %(work)s;
}
/* Scrolled pages in a side panel show the panel's white instead of the window color. */
QWidget#Panel QScrollArea, QWidget#Panel QScrollArea > QWidget#qt_scrollarea_viewport,
QWidget#Panel QScrollArea > QWidget#qt_scrollarea_viewport > QWidget {
    background: transparent;
}
QWidget#PanelHeader {
    background: %(panel)s;
    border-bottom: 1px solid %(line)s;
}
QLabel#PanelTitle {
    font-size: 11px;
    font-weight: 600;
    color: %(text2)s;
}QLabel#EmptyHint {
    color: %(text3)s;
}
QToolButton#PanelButton {
    color: %(text2)s;
    font-size: 14px;
}

QTreeWidget {
    background: %(work)s;
    border: 0;
    outline: 0;
    show-decoration-selected: 1;
}
QTreeWidget::item {
    height: 24px;
}
QTreeWidget#ProjectTree::item {
    padding-left: 8px;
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
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    border-bottom-left-radius: 0;
    border-bottom-right-radius: 0;
}
QTabBar::close-button {
    image: url(%(close_img)s);
    subcontrol-position: right;
    width: 18px;
    height: 18px;
    border-radius: 4px;
}
QTabBar::close-button:hover {
    background: %(accent_bg)s;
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
QTabWidget#EditorTabs::pane {
    border: 1px solid %(accent)s;
    top: -1px;
    background: %(work)s;
}
QTabWidget#EditorTabs > QTabBar::tab {
    margin-right: 0;
}
QTabWidget#EditorTabs > QTabBar::tab:!selected {
    height: 32px;
    border-bottom: 1px solid %(accent)s;
}
QTabWidget#EditorTabs > QTabBar::tab:selected {
    border-color: %(accent)s;
    border-top: 3px solid %(accent)s;
    border-bottom: 1px solid %(work)s;
    margin-bottom: -1px;
}

QStatusBar {
    background: %(work)s;
    border-top: 1px solid %(edge)s;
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

QComboBox, QAbstractSpinBox {
    height: 26px;
    padding: 0 8px;
    border: 1px solid %(line2)s;
    border-radius: 4px;
    background: %(work)s;
    selection-background-color: %(accent_bg)s;
    selection-color: %(ink)s;
}
QComboBox:focus, QAbstractSpinBox:focus {
    border-color: %(accent)s;
}
QComboBox:disabled, QAbstractSpinBox:disabled {
    color: %(disabled)s;
    background: %(panel)s;
}
QComboBox::drop-down {
    border: 0;
    width: 18px;
}
QComboBox::down-arrow {
    image: url(%(chevron_img)s);
    width: 18px;
    height: 18px;
}
QComboBox QAbstractItemView {
    border: 1px solid %(line2)s;
    background: %(work)s;
    outline: 0;
    selection-background-color: %(accent_bg)s;
    selection-color: %(ink)s;
}
QComboBox QAbstractItemView::item {
    min-height: 24px;
    padding: 0 8px;
}
QAbstractSpinBox {
    qproperty-buttonSymbols: NoButtons;
}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    width: 0;
    border: 0;
}

QCheckBox {
    spacing: 6px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid %(line2)s;
    border-radius: 3px;
    background: %(work)s;
}
QCheckBox::indicator:hover {
    border-color: %(accent)s;
}
QCheckBox::indicator:checked {
    background: %(accent)s;
    border-color: %(accent)s;
    image: url(%(check_img)s);
}
QCheckBox::indicator:disabled {
    background: %(panel)s;
    border-color: %(line)s;
}
QCheckBox::indicator:checked:disabled {
    background: %(disabled)s;
    border-color: %(disabled)s;
}
"""


def stylesheet():
    return _STYLESHEET % {
        "ink": INK, "text2": TEXT2, "text3": TEXT3, "accent": ACCENT, "accent_bg": ACCENT_BG,
        "panel": PANEL, "work": WORK, "line": LINE, "line2": LINE2, "disabled": DISABLED, "edge": PANEL_EDGE,
        "tip_bg": TIP_BG, "tip_border": TIP_BORDER, "tip_text": TIP_TEXT,
        "chevron_img": _asset("chevron_down"), "check_img": _asset("check"), "close_img": _asset("close"),
    }


def apply(app: QApplication):
    # Fusion draws the same everywhere; the native Windows style would follow the
    # system dark mode, and XYplane has one light theme only.
    # Each setter below restyles every live widget even when nothing changes, so a value already in place is
    # left alone.
    # The style cannot be asked for its name: under a style sheet Qt wraps it in a nameless proxy.
    if not app.property("xyplane_fusion"):
        app.setStyle("Fusion")
        app.setProperty("xyplane_fusion", True)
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
    if app.palette() != palette:
        app.setPalette(palette)
    font = ui_font()
    font.setPixelSize(12)
    if app.font() != font:
        app.setFont(font)
    sheet = stylesheet()
    if app.styleSheet() != sheet:
        app.setStyleSheet(sheet)
