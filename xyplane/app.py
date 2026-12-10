import ctypes
import sys
import traceback

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from xyplane.ui import theme
from xyplane.ui.splash import SplashScreen

APP_NAME = theme.APP_NAME
ICON_PATH = theme.ROOT / "branding" / "windows" / "xyplane-light.ico"


def main():
    if sys.platform == "win32":
        # Without its own AppUserModelID, Windows groups the window under
        # python.exe and shows the Python icon in the taskbar.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("XYplane.App")

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    theme.apply(app)

    splash = SplashScreen()
    splash.show()

    def step(text, pct):
        splash.set_step(text, pct)
        app.processEvents()

    try:
        step("Starting…", 5)
        step("Loading interface…", 25)
        from xyplane.ui.mainwindow import MainWindow

        from xyplane.ui import analysis, assistant, board, graph, importer, sheet, statusbar

        step("Preparing the project…", 60)
        window = MainWindow()
        # The order sets the order of toolbar groups. The Book toolbar reads Plot | column buttons | kind
        # buttons, so graph adds its last group after sheet. Menus have a fixed order.
        for module in (graph, sheet):
            module.install(window)
        graph.install_kind_buttons(window)
        for module in (board, importer, analysis, statusbar, assistant):
            module.install(window)
        step("Opening the window…", 90)
        window.show()
    except Exception:
        splash.show_error("XYplane could not start.", traceback.format_exc())
        splash.closed.connect(app.quit)
        return app.exec()

    step("Ready", 100)
    splash.finish(window)
    return app.exec()
