import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5"])
def test_window_layout_at_scale(scale):
    # Qt selects the screen scale when QApplication starts.
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale)
    if sys.platform == "win32":
        env.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["WINDIR"]) / "Fonts"))
    subprocess.run([sys.executable, "-m", "tests.test_window_scaling", scale],
                   cwd=root, env=env, check=True, timeout=60)


def check_layout(scale):
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QRegion
    from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionHeader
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
        book = window.new_item("book")
        editor = window.open_item(window.new_item("graph"))
        bar, props = editor.page_bar, editor.properties
        window.show()
        assert window.devicePixelRatioF() == pytest.approx(scale)
        assert QFontInfo(bar.copy.font()).family() == family
        for width in (1024, 1280, 1600, 1920):
            window.resize(width, 640)
            app.processEvents()
            assert window.width() == width
            compact = width == 1024
            assert window._compact_panels == compact
            if compact:
                assert not window._tree.isVisible() and not window._properties.isVisible()
                assert all(button.isVisible() for _, button, _ in window._panel_buttons)
                window.show_project_panel()
                assert window._tree.isVisible()
                window._panel_buttons[1][1].click()
                app.processEvents()
                assert window._right_split.y() > bar.mapTo(window.centralWidget(), bar.rect().bottomLeft()).y()
                assert window._right_split.parentWidget() is window.centralWidget()
            else:
                assert window._split.count() == 3 and window._properties.isVisible()
            for widget in (bar.copy, bar.export, props.copy_style, props.copy_all, props.paste):
                assert QRegion(widget.rect()).subtracted(widget.visibleRegion()).isEmpty(), (width, family, widget)
                assert widget.width() >= widget.sizeHint().width() - 1, (width, family, widget)
            format_widget = bar.format if bar.format.isVisible() else bar.format_options
            assert QRegion(format_widget.rect()).subtracted(format_widget.visibleRegion()).isEmpty()
            if bar.page_button.isVisible():
                assert QRegion(bar.page_button.rect()).subtracted(bar.page_button.visibleRegion()).isEmpty()
                bar.page_button.click()
                app.processEvents()
            for spin in (bar.width_mm, bar.height_mm, bar.dpi):
                assert QRegion(spin.rect()).subtracted(spin.visibleRegion()).isEmpty()
                longest = spin.textFromValue(spin.maximum()) + spin.suffix()
                assert spin.lineEdit().contentsRect().width() >= spin.fontMetrics().horizontalAdvance(longest)
            bar.page_dialog.hide()
            if compact:
                for _, button, _ in window._panel_buttons:
                    button.click()
                assert not window._tree.isVisible() and not window._properties.isVisible()
            assert editor.view.width() > 0 and editor.view.height() > 0
            book_editor = window.open_item(book)
            app.processEvents()
            for zoom in (1.0, 1.5):
                book_editor.set_zoom(zoom)
                header = book_editor.frozen.verticalHeader()
                assert header.width() == book_editor.view.verticalHeader().width()
                for row, label in enumerate(sheet.META_LABELS):
                    option = QStyleOptionHeader()
                    option.initFrom(header)
                    option.orientation = header.orientation()
                    option.section = row
                    option.text = label
                    option.rect = header.rect()
                    content = header.style().subElementRect(QStyle.SE_HeaderLabel, option, header)
                    needed = header.fontMetrics().horizontalAdvance(label)
                    assert content.width() >= needed, (width, scale, family, label, content.width(), needed)
            book_editor.zoom_fit()
            window.open_item(editor.graph)
        window.setWindowModified(False)
        window.close()


if __name__ == "__main__":
    check_layout(float(sys.argv[1]))
