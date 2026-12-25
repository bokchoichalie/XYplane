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
    choices = (("Segoe UI", "Helvetica Neue", "DejaVu Sans"), ("Consolas", "Menlo", "DejaVu Sans Mono"))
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
        bar = editor.page_bar
        window.show()
        assert window.devicePixelRatioF() == pytest.approx(scale)
        assert QFontInfo(bar.copy.font()).family() == family
        for width in (1024, 1280, 1600, 1920):
            window.resize(width, 640)
            app.processEvents()
            assert window.width() == width
            compact = width == 1024
            assert window._compact_panels == compact
            assert window._split.count() == 3
            if compact:
                assert not window._tree.isVisible() and not window._properties.isVisible()
                assert all(button.isVisible() for _, button, _ in window._panel_buttons)
                alone = editor.view.width()
                window.show_project_panel()
                app.processEvents()
                assert window._tree.isVisible()
                window._panel_buttons[1][1].click()
                app.processEvents()
                # Opened panels take room in the row: the graph gets narrower and nothing covers it.
                assert editor.view.width() < alone
                assert window._right_split.parentWidget() is window._split
                assert window._split.sizes()[0] > 0 and window._split.sizes()[2] > 0
            else:
                assert window._properties.isVisible()
            # The format drop-down has a fixed width of its own (see _PageBar), so only the buttons are measured.
            shown = [bar.copy, bar.export] + ([bar.format] if bar.format.isVisible() else [])
            shown += [bar.formats.menu_button] if bar.stage == bar.MENU else [bar.formats.paste, bar.formats.copy_seg]
            for widget in shown:
                assert QRegion(widget.rect()).subtracted(widget.visibleRegion()).isEmpty(), (width, family, widget)
                assert widget.width() >= widget.minimumSizeHint().width() - 1, (width, family, widget)
            for widget in shown:
                if widget is not bar.formats.copy_seg:
                    assert widget.width() >= widget.sizeHint().width() - 1, (width, family, widget)
            field = bar.dpi
            assert QRegion(field.rect()).subtracted(field.visibleRegion()).isEmpty()
            assert field.edit.contentsRect().width() >= field.edit.fontMetrics().horizontalAdvance("2400")
            assert QRegion(bar.rect()).subtracted(bar.visibleRegion()).isEmpty()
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
