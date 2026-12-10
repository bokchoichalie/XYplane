import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5"])
def test_graph_window_layout_at_scale(scale):
    # Qt selects the screen scale when QApplication starts.
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale)
    if sys.platform == "win32":
        env.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["WINDIR"]) / "Fonts"))
    subprocess.run([sys.executable, "-m", "tests.test_window_scaling", scale],
                   cwd=root, env=env, check=True, timeout=60)


def check_layout(scale):
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QRegion
    from PySide6.QtWidgets import QApplication
    from xyplane.ui import analysis, assistant, board, graph, importer, sheet, statusbar, theme
    from xyplane.ui.mainwindow import MainWindow

    app = QApplication([])
    theme.apply(app)
    families = QFontDatabase.families()
    choices = (("Segoe UI", "DejaVu Sans"), ("Consolas", "DejaVu Sans Mono"))
    for candidates in choices:
        family = next(name for name in candidates if name in families)
        font = QFont(family)
        font.setPixelSize(13)
        app.setFont(font)
        window = MainWindow()
        for module in (graph, sheet):
            module.install(window)
        graph.install_kind_buttons(window)
        for module in (board, importer, analysis, statusbar, assistant):
            module.install(window)
        editor = window.open_item(window.new_item("graph"))
        bar, props = editor.page_bar, editor.properties
        window.show()
        assert window.devicePixelRatioF() == pytest.approx(scale)
        assert QFontInfo(bar.copy.font()).family() == family
        for width in (1024, 1280, 1600, 1920):
            window.resize(width, 640)
            app.processEvents()
            assert window.width() == width
            for widget in (bar.width_mm, bar.height_mm, bar.dpi, bar.format, bar.pixels, bar.copy,
                           bar.export, props.copy_style, props.copy_all, props.paste):
                assert QRegion(widget.rect()).subtracted(widget.visibleRegion()).isEmpty(), (width, family, widget)
                assert widget.width() >= widget.sizeHint().width() - 1, (width, family, widget)
            for spin in (bar.width_mm, bar.height_mm, bar.dpi):
                longest = spin.textFromValue(spin.maximum()) + spin.suffix()
                assert spin.lineEdit().contentsRect().width() >= spin.fontMetrics().horizontalAdvance(longest)
            assert editor.view.width() > 0 and editor.view.height() > 0
        window.setWindowModified(False)
        window.close()


if __name__ == "__main__":
    check_layout(float(sys.argv[1]))
