import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QUndoCommand
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from xyplane import xypfile
from xyplane.model import Book, Folder, Graph, Project
from xyplane.ui import theme
from xyplane.ui.commands import Command, CommandButton
from xyplane.ui.mainwindow import STATUS_BAR_HEIGHT, TAB_TOP_GAP, MainWindow, graphs_using_book, iter_nodes, kind_of
from xyplane.ui.splash import SplashScreen, animations_enabled


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = MainWindow()
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


def names(project):
    return [(kind_of(n), n.name) for n in iter_nodes(project.root)]


def test_window_shows_with_all_panels(window):
    assert window.isVisible()
    assert window.windowTitle() == "Untitled[*] - XYplane"
    assert list(window._menus) == ["File", "Data", "Plot", "Analyze", "Statistics", "DOE", "Reliability", "Help"]
    assert window._project_panel.isVisible() and window._properties.isVisible()
    assert window._assistant.collapsed
    assert window._properties.minimumWidth() == 240 and window._properties.maximumWidth() == 400
    assert window.minimumSize().width() == 1024 and window.minimumSize().height() == 640
    assert window._split.sizes()[0] > 0 and window._split.sizes()[2] > 0


def test_assistant_expands(window):
    window._assistant.set_collapsed(False)
    assert not window._assistant.collapsed
    assert window._assistant.maximumHeight() > 1000
    window._assistant.set_collapsed(True)
    assert window._assistant.maximumHeight() == window._assistant.header.height()


def test_folding_a_panel_gives_its_space_to_the_neighbour(window):
    QApplication.processEvents()
    for panel, split, position in ((window._assistant, window._left_split, 1),
                                   (window._analysis, window._right_split, 0)):
        panel.set_collapsed(False)
        QApplication.processEvents()
        assert split.sizes()[position] > panel.header.height()
        panel.set_collapsed(True)
        QApplication.processEvents()
        sizes = split.sizes()
        assert sizes[position] == panel.header.height()
        assert sizes[1 - position] == pytest.approx(split.height() - split.handleWidth() - panel.header.height(), abs=2)


def test_properties_folds_and_analysis_takes_its_room(window):
    QApplication.processEvents()
    props, analysis, split = window._properties, window._analysis, window._right_split
    analysis.set_collapsed(False)
    props.header.fold.click()
    QApplication.processEvents()
    assert props.collapsed and split.sizes()[1] == props.header.height()
    assert split.sizes()[0] == pytest.approx(split.height() - split.handleWidth() - props.header.height(), abs=2)
    assert split.handleWidth() == 1
    # Both folded: two header bars at the top, empty room under them, and the window row keeps its height.
    row_height = window._split.height()
    analysis.set_collapsed(True)
    QApplication.processEvents()
    assert split.sizes()[0] == analysis.header.height()
    assert props.header.geometry().top() == 0 and props._empty.isHidden()
    assert window._split.height() == row_height
    props.set_collapsed(False)
    QApplication.processEvents()
    assert not props.collapsed and split.sizes()[1] > props.header.height() * 3


def test_editor_tab_icon_and_name_sit_like_a_project_row(window, qapp):
    theme.apply(qapp)
    window.register_editor("book", lambda item, win: QLabel(item.name))
    window.new_item("book")
    window.new_item("book")
    window.show()
    QApplication.processEvents()
    bar = window._active_tabs.tabBar()
    for index in range(bar.count()):
        icon, x, baseline, room, font = bar.label_layout(index)
        rect = bar.tabRect(index)
        # A 16 px icon, a fixed gap to the name, and the icon centered on the capital letters.
        assert icon.size() == QSize(16, 16) and icon.left() == rect.left() + bar.PAD
        assert x - icon.right() - 1 == bar.ICON_GAP
        assert abs(icon.center().y() + 0.5 - (baseline - QFontMetrics(font).capHeight() / 2)) <= 1
        # The tab is wide enough for the whole name in either weight.
        assert QFontMetrics(font).horizontalAdvance(bar.tabText(index)) <= room
    assert bar.tabText(0) == "Book 1"


def test_current_editor_tab_line_has_a_straight_lower_edge(window, qapp):
    theme.apply(qapp)
    window.register_editor("book", lambda item, win: QLabel(item.name))
    window.new_item("book")
    window.show()
    QApplication.processEvents()
    bar = window._active_tabs.tabBar()
    rect = bar.tabRect(bar.currentIndex())
    image = bar.grab().toImage()
    accent, work = QColor(theme.ACCENT).name(), QColor(theme.WORK).name()
    # The row under the line is paper right up to the side borders, and the line is full under the round ends.
    below = rect.top() + bar.TOP_LINE
    assert {image.pixelColor(x, below).name() for x in range(rect.left() + 1, rect.right())} == {work}
    assert image.pixelColor(rect.left() + 2, below - 1).name() == accent
    assert image.pixelColor(rect.right() - 2, below - 1).name() == accent


def test_other_tabs_underline_runs_on_the_pane_top_line(window, qapp):
    theme.apply(qapp)
    window.register_editor("book", lambda item, win: QLabel(item.name))
    window.new_item("book")
    window.new_item("book")
    window.show()
    tabs = window._active_tabs
    bar = tabs.tabBar()
    tabs.setCurrentIndex(0)
    QApplication.processEvents()
    image = tabs.grab().toImage()
    accent = QColor(theme.ACCENT).name()

    def accent_rows(x):
        return [y for y in range(bar.height() + 4) if image.pixelColor(x, y).name() == accent]

    other = bar.tabRect(1)
    pane_x = other.right() + 20
    # The line under the other tab, the pane's top rule beside it and the end of the current tab's side border
    # are one row, so the line has no step and the border does not reach below it.
    line = accent_rows(pane_x)
    assert len(line) == 1
    assert accent_rows(other.center().x()) == line
    assert max(accent_rows(bar.tabRect(0).right())) == line[0]


def test_menu_items_and_tool_buttons_sit_in_the_middle_of_their_rows(window, qapp):
    from PySide6.QtWidgets import QMenuBar, QToolButton

    theme.apply(qapp)
    window.show()
    QApplication.processEvents()
    row = window.menuWidget()
    bar = row.findChild(QMenuBar)
    # Each row ends in a 1 px rule; the items are centered in the space above it.
    room = row.height() - 1
    for action in bar.actions():
        item = bar.actionGeometry(action).translated(bar.mapTo(row, QPoint(0, 0)))
        assert abs(item.top() - (room - item.bottom() - 1)) <= 1
    tools = window._toolbar
    room = tools.height() - 1
    buttons = [b for b in tools.findChildren(QToolButton) if b.isVisible() and b.height() > 20]
    assert buttons
    for button in buttons:
        top = button.mapTo(tools, QPoint(0, 0)).y()
        assert abs(top - (room - top - button.height())) <= 1


def test_editor_tabs_keep_a_gap_below_the_toolbar(window):
    window.register_editor("book", lambda item, win: QLabel(item.name))
    window.new_item("book")
    window.show()
    QApplication.processEvents()
    tabs = window._active_tabs
    assert tabs.mapTo(window._center, QPoint(0, 0)).y() == TAB_TOP_GAP > 0


def test_panel_headers_are_tinted_bars_and_meet_one_line(window, qapp):
    # The column frames come from the app style sheet.
    theme.apply(qapp)
    QApplication.processEvents()
    header = window._properties.header
    img = header.grab().toImage()
    assert img.pixelColor(header.width() - 4, 4).name().upper() == theme.PANEL_HEAD
    assert header.title.palette().color(header.title.foregroundRole()).name().upper() == theme.INK
    # A folded Analysis has no rule of its own and a 1 px handle: one line between the two header bars.
    window._analysis.set_collapsed(True)
    assert window._analysis.header.property("ruled") is False and window._right_split.handleWidth() == 1
    window._analysis.set_collapsed(False)
    assert window._analysis.header.property("ruled") is True and window._right_split.handleWidth() > 1
    # Each side column has a dark frame on its sides; the handles next to the work area draw no line.
    for column in (window._left_split, window._right_split):
        img = column.grab().toImage()
        middle = column.height() // 2
        for x in (0, column.width() - 1):
            assert img.pixelColor(x, middle).name().upper() == theme.PANEL_EDGE
    handle = window._split.handle(2).grab().toImage()
    assert all(handle.pixelColor(x, handle.height() // 2).name().upper() != theme.PANEL_EDGE
               for x in range(handle.width()))


def test_selected_tree_row_has_accent_bar(window):
    window.new_item("folder")
    item = window._tree.currentItem()
    window._tree.setCurrentItem(item)
    QApplication.processEvents()
    rect = window._tree.visualItemRect(item)
    image = window._tree.viewport().grab().toImage()
    assert image.pixelColor(0, rect.center().y()).name().upper() == theme.ACCENT


def test_panel_titles_are_letter_spaced(window):
    spacing = window._project_panel.title.font().letterSpacing()
    assert spacing == pytest.approx(theme.PANEL_TITLE_SPACING_PX, abs=0.02)


def test_number_fields_have_no_arrow_buttons(qapp):
    from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox
    theme.apply(qapp)
    for box in (QSpinBox(), QDoubleSpinBox()):
        box.show()
        assert box.buttonSymbols() == box.ButtonSymbols.NoButtons
        box.setValue(5)
        QTest.keyClick(box, Qt.Key_Up)
        assert box.value() == 6


def test_theme_has_no_extra_tab_hover_or_pressed_colors_and_marks_labeled_buttons(window):
    assert "QTabBar::tab:hover" not in theme.stylesheet()
    assert "#CDEAEE" not in theme.stylesheet()
    assert CommandButton(window.commands, "file.save").property("labeled") is False
    button = CommandButton(window.commands, "file.save")
    button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    assert button.property("labeled") is True


def test_registered_editor_opens_tab(window):
    calls = []

    def factory(item, win):
        calls.append((item, win))
        return QLabel(f"editor of {item.name}")

    window.register_editor("book", factory)
    node = window.new_item("book")
    assert calls == [(node, window)]
    assert window._tabs.count() == 1
    assert window._tabs.tabText(0) == "Book 1"
    assert window._tabs.widget(0).text() == "editor of Book 1"
    assert window.current_editor() is window._tabs.widget(0)

    window.open_item(node)
    assert len(calls) == 1 and window._tabs.count() == 1

    window._tabs.tabCloseRequested.emit(0)
    assert window._tabs.count() == 0
    assert window.open_items() == []


def test_unregistered_kind_gets_placeholder(window):
    node = window.new_item("graph")
    assert window._tabs.count() == 1
    assert "graph editor is not installed" in window._tabs.widget(0).text()
    assert kind_of(node) == "graph"


def test_register_editor_rejects_unknown_kind(window):
    with pytest.raises(ValueError):
        window.register_editor("folder", lambda item, win: QLabel())


def test_failing_editor_falls_back_to_placeholder(window):
    def broken(item, win):
        raise RuntimeError("boom")

    window.register_editor("note", broken)
    window.new_item("note")
    assert "boom" in window._tabs.widget(0).text()


def test_tree_activation_opens_item(window):
    window.register_editor("note", lambda item, win: QLabel("note"))
    node = window.new_item("note")
    window.close_item(node)
    assert window._tabs.count() == 0
    item = window._tree_items[node.id]
    window._tree.itemActivated.emit(item, 0)
    assert window._tabs.count() == 1


@pytest.mark.parametrize("kind", ["graph", "board", "book", "note", "folder"])
def test_tree_double_click_renames_the_item_in_place(window, qapp, kind):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QLineEdit
    from PySide6.QtTest import QTest
    node = window.new_item(kind)
    tree = window._tree
    view = tree.viewport()
    item = window._tree_items[node.id]
    old = node.name

    def double_click():
        # The whole sequence of a real double click: the first click opens the item, the second renames it.
        pos = QPointF(tree.visualItemRect(item).center())
        for kind_, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton),
                               (QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonDblClick, Qt.LeftButton),
                               (QEvent.MouseButtonRelease, Qt.NoButton)):
            QApplication.sendEvent(view, QMouseEvent(kind_, pos, view.mapToGlobal(pos), Qt.LeftButton, buttons,
                                                     Qt.NoModifier))
        qapp.processEvents()
        editors = [e for e in view.findChildren(QLineEdit) if e.isVisible()]
        assert len(editors) == 1 and editors[0].text() == node.name
        return editors[0]

    editor = double_click()
    editor.setText("  Tensile log  ")
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()
    assert node.name == item.text(0) == "Tensile log"
    window.undo_stack.undo()
    assert node.name == item.text(0) == old
    editor = double_click()
    editor.setText("   ")
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()
    assert node.name == item.text(0) == old


@pytest.mark.parametrize("how", ["f2", "command"])
def test_f2_and_rename_command_type_the_name_in_place(window, qapp, monkeypatch, how):
    from PySide6.QtWidgets import QInputDialog, QLineEdit
    from PySide6.QtTest import QTest
    book = window.new_item("book")
    tree = window._tree
    tree.setCurrentItem(window._tree_items[book.id])
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: pytest.fail("no dialog"))
    if how == "f2":
        QTest.keyClick(tree, Qt.Key_F2)
    else:
        window.commands.run("tree.rename")
    qapp.processEvents()
    editors = tree.viewport().findChildren(QLineEdit)
    assert len(editors) == 1 and editors[0].text() == book.name
    editors[0].setText("Tensile")
    QTest.keyClick(editors[0], Qt.Key_Return)
    qapp.processEvents()
    assert book.name == "Tensile"


def test_graph_an_analysis_made_has_the_red_result_icon(window):
    from xyplane.ui import theme as ui_theme
    book = window.new_item("book")
    g1, g2 = window.new_item("graph"), window.new_item("graph")
    window.open_item(g2)

    def image(icon):
        return icon.pixmap(16, 16).toImage()

    red = image(ui_theme.icon("Result_Graph"))
    book.meta["analyses"] = [{"id": "r", "outputs": {"graph": g2.id}}]
    window.project_changed.emit(window.project)
    assert image(window._tree_items[g2.id].icon(0)) == red
    assert image(window._tree_items[g1.id].icon(0)) != red
    area = window._area_of(window._open[g2.id])
    assert image(area.tabIcon(area.indexOf(window._open[g2.id]))) == red
    book.meta["analyses"] = []
    window.project_changed.emit(window.project)
    assert image(window._tree_items[g2.id].icon(0)) != red
    assert image(area.tabIcon(area.indexOf(window._open[g2.id]))) != red


def test_right_click_offers_no_menu_to_hide_the_toolbar(window):
    assert window.createPopupMenu() is None
    assert window._toolbar.isVisible()


def test_command_shows_in_menu_and_toolbar(window):
    ran = []
    window.commands.register(Command("test.hello", "Hello", "Save", "Ctrl+H", "Say hello", lambda: ran.append(1)))
    window.add_to_menu("Data", "test.hello")
    button = window.add_to_toolbar("test.hello")
    action = window.commands.action("test.hello")

    assert action in window.menu("Data").actions()
    assert isinstance(button, CommandButton) and button.defaultAction() is action
    assert any(b.defaultAction() is action for b in window.findChildren(CommandButton))
    assert action in window.actions()

    button.click()
    window.menu("Data").actions()[0].trigger()
    assert ran == [1, 1]


def test_file_commands_use_one_action_in_menu_and_toolbar(window):
    for command_id in ("file.new", "file.open", "file.save"):
        action = window.commands.action(command_id)
        assert action in window.menu("File").actions()
        assert any(b.defaultAction() is action for b in window.findChildren(CommandButton))


def test_set_properties_and_status_message(window):
    panel = QLabel("props")
    window.set_properties(panel)
    assert window._properties.widget is panel and panel.isVisible()
    assert not window._properties._empty.isVisible()
    other = QLabel("other")
    window.set_properties(other)
    assert panel.parent() is None
    window.set_properties(None)
    assert window._properties.widget is None
    assert window._properties._empty.isVisible()

    window.status_message("Hello")
    assert window.statusBar().currentMessage() == "Hello"


def test_new_items_get_unique_names_and_go_into_selected_folder(window):
    emitted = []
    window.project_changed.connect(emitted.append)
    folder = window.new_item("folder")
    assert isinstance(folder, Folder) and folder.name == "Folder 1"
    window.new_item("book")
    assert [n.name for n in folder.children] == ["Book 1"]
    window.new_item("book")
    assert [n.name for n in folder.children] == ["Book 1", "Book 2"]
    assert len(emitted) == 3 and all(p is window.project for p in emitted)
    assert window.isWindowModified()
    book = folder.children[0]
    assert [s.name for s in book.sheets] == ["Sheet1"]


def test_new_save_open_roundtrip(window, tmp_path):
    window.new_item("folder")
    window.new_item("book")
    window.new_item("graph")
    window.new_item("board")
    window.new_item("note")
    expected = names(window.project)
    assert len(expected) == 5

    path = tmp_path / "work.xyp"
    assert window.save_project(path)
    assert path.is_file()
    assert not window.isWindowModified()
    assert window.windowTitle() == "work.xyp[*] - XYplane"
    assert window.project_path == path

    window._set_project(Project(), None)
    assert names(window.project) == []
    assert window.project_path is None
    assert window._tree.topLevelItemCount() == 1 and window._tree.topLevelItem(0).childCount() == 0
    assert window._tabs.count() == 0

    assert window.open_project(path)
    assert names(window.project) == expected
    assert window._tree.topLevelItemCount() == 1 and window._tree.topLevelItem(0).childCount() == 1
    assert window.project_path == path
    assert not window.isWindowModified()
    assert names(xypfile.load(path)) == expected


def test_save_as_adds_extension(window, tmp_path):
    window.new_item("book")
    assert window.save_project_as(tmp_path / "plain")
    assert (tmp_path / "plain.xyp").is_file()


def test_open_bad_file_reports_and_keeps_project(window, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(window, "show_error", lambda text, details="": errors.append(text))
    bad = tmp_path / "bad.xyp"
    bad.write_bytes(b"not a zip")
    window.new_item("note")
    window.setWindowModified(False)
    assert not window.open_project(bad)
    assert errors and "bad.xyp" in errors[0]
    assert names(window.project) == [("folder", "Folder 1"), ("note", "Note 1")]


def test_new_project_starts_another_program_and_keeps_this_project(window, monkeypatch):
    from xyplane.ui import mainwindow
    window.new_item("book")
    started = []
    monkeypatch.setattr(mainwindow.QProcess, "startDetached",
                        lambda program, args, cwd: started.append((program, args, cwd)) or (True, 1))
    asked = []
    monkeypatch.setattr(window, "confirm_discard", lambda: asked.append(True) or True)
    window.commands.action("file.new").trigger()
    (program, args, cwd), = started
    assert program == mainwindow.new_instance_command()[0] and args[-1] == mainwindow.NEW_FLAG
    assert names(window.project) == [("folder", "Folder 1"), ("book", "Book 1")]
    assert window.isWindowModified() and asked == []
    errors = []
    monkeypatch.setattr(window, "show_error", lambda text, details="": errors.append(text))
    monkeypatch.setattr(mainwindow.QProcess, "startDetached", lambda *a: (False, 0))
    assert not window.new_project() and errors


def test_new_instance_command_runs_the_package_or_the_frozen_program(monkeypatch):
    from xyplane.ui import mainwindow
    program, args = mainwindow.new_instance_command()
    assert Path(program).name in ("pythonw.exe", "python.exe", "python") and args == ["-m", "xyplane", "--new"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\XYplane\XYplane.exe")
    assert mainwindow.new_instance_command() == (r"C:\Apps\XYplane\XYplane.exe", ["--new"])


def test_undo_commands_follow_stack(window):
    undo, redo = window.commands.action("edit.undo"), window.commands.action("edit.redo")
    assert not undo.isEnabled() and not redo.isEnabled()
    state = []

    class Step(QUndoCommand):
        def redo(self):
            state.append(1)

        def undo(self):
            state.pop()

    window.undo_stack.push(Step())
    assert undo.isEnabled() and not redo.isEnabled()
    assert window.isWindowModified()
    undo.trigger()
    assert state == [] and redo.isEnabled()


def test_palette_runs_command(window):
    window.show_palette()
    window._palette.set_query("new book")
    assert window._palette.result_ids() == ["file.new_book"]
    window._palette.run_current()
    assert [n.name for n in iter_nodes(window.project.root)] == ["Folder 1", "Book 1"]


def test_project_replaced_signal_and_tabs_closed(window, tmp_path):
    window.new_item("book")
    path = tmp_path / "a.xyp"
    window.save_project(path)
    seen = []
    window.project_changed.connect(seen.append)
    window.open_project(path)
    assert len(seen) == 1 and seen[0] is window.project
    assert window._tabs.count() == 0


def test_splash_set_step(qapp):
    splash = SplashScreen(animate=False)
    assert not splash.animating
    splash.show()
    splash.set_step("Loading interface…", 40)
    assert splash.step_text == "Loading interface…" and splash.percent == 40
    splash.set_step("x", 250)
    assert splash.percent == 100
    splash.set_step("x", -5)
    assert splash.percent == 0
    assert splash.grab().size().width() == splash.width()
    closed = []
    splash.closed.connect(lambda: closed.append(1))
    splash.finish()
    assert closed == [1] and not splash.isVisible()


def test_splash_animations_run_when_enabled(qapp):
    splash = SplashScreen(animate=True)
    splash.show()
    assert splash.animating
    assert splash._appear < 1.0 and splash._draw == 0.0 and splash._plane == 0.0
    assert splash._sheen_anim.state() == splash._sheen_anim.State.Running
    splash.finish()


def test_splash_without_animation_is_complete_at_once(qapp):
    splash = SplashScreen(animate=False)
    splash.show()
    assert (splash._appear, splash._draw, splash._plane) == (1.0, 1.0, 1.0)
    assert splash._sheen_anim.state() != splash._sheen_anim.State.Running
    splash.finish()


def test_splash_error_state(qapp):
    splash = SplashScreen(animate=False)
    splash.show()
    splash.show_error("Could not load.", "trace line")
    assert splash.error_message == "Could not load."
    assert splash._copy_button.isVisible() and splash._close_button.isVisible()
    splash.copy_details()
    assert QApplication.clipboard().text() == "trace line"
    assert splash._copy_button.text() == "Copied"
    # A click does not hide an error.
    from PySide6.QtTest import QTest
    QTest.mouseClick(splash, Qt.LeftButton)
    assert splash.isVisible()
    splash._close_button.click()
    assert not splash.isVisible()


def test_splash_click_hides_while_loading(qapp):
    from PySide6.QtTest import QTest
    splash = SplashScreen(animate=False)
    splash.show()
    QTest.mouseClick(splash, Qt.LeftButton)
    assert not splash.isVisible()
    splash.set_step("still loading", 50)
    assert splash.percent == 50
    splash.finish()


def test_animations_enabled_returns_bool():
    assert isinstance(animations_enabled(), bool)


class _KindLabel(QLabel):
    def __init__(self, kind, props=None):
        super().__init__(kind)
        self.editor_kind = kind
        self._props = props

    def properties_widget(self):
        return self._props


def shown(window, button):
    window._toolbar.layout().activate()
    return button.isVisible()


def test_toolbar_buttons_follow_editor_kind(window):
    for kind in ("book", "graph"):
        window.register_editor(kind, lambda item, win, k=kind: _KindLabel(k))
    window.commands.register(Command("test.book_only", "Book only", "Save", "", "", lambda: None))
    window.commands.register(Command("test.graph_only", "Graph only", "Save", "", "", lambda: None))
    window.commands.register(Command("test.always", "Always", "Save", "", "", lambda: None))
    book_btn = window.add_to_toolbar("test.book_only", "book")
    graph_btn = window.add_to_toolbar("test.graph_only", kind="graph")
    always_btn = window.add_to_toolbar("test.always")
    assert shown(window, always_btn) and not shown(window, book_btn) and not shown(window, graph_btn)

    book = window.new_item("book")
    assert shown(window, book_btn) and not shown(window, graph_btn) and shown(window, always_btn)
    graph = window.new_item("graph")
    assert not shown(window, book_btn) and shown(window, graph_btn) and shown(window, always_btn)
    window.open_item(book)
    assert shown(window, book_btn) and not shown(window, graph_btn)
    window.close_item(book)
    window.close_item(graph)
    assert not shown(window, book_btn) and not shown(window, graph_btn) and shown(window, always_btn)
    with pytest.raises(ValueError):
        window.add_to_toolbar("test.always", "folder")


def test_properties_follow_current_editor(window):
    props_a, props_b = QLabel("a"), QLabel("b")
    window.register_editor("book", lambda item, win: _KindLabel("book", props_a))
    window.register_editor("graph", lambda item, win: _KindLabel("graph", props_b))
    window.register_editor("note", lambda item, win: _KindLabel("note"))
    book = window.new_item("book")
    graph = window.new_item("graph")
    assert window._properties.widget is props_b
    window.open_item(book)
    assert window._properties.widget is props_a
    note = window.new_item("note")
    assert window._properties.widget is None
    # Closing a tab hands the panel to the tab that becomes current, and an editor that is not current cannot change it.
    window.close_item(note)
    assert window._properties.widget is props_b
    window.open_item(book)
    other = window._open[graph.id]
    other._props = QLabel("late")
    window.refresh_properties(other)
    assert window._properties.widget is props_a
    window.current_editor()._props = props_b
    window.refresh_properties(window.current_editor())
    assert window._properties.widget is props_b


def test_analysis_panel_starts_folded_and_holds_a_widget(window):
    assert not window.analysis_expanded and window._analysis.collapsed
    assert window._analysis.maximumHeight() == window._analysis.header.height()
    window.expand_analysis(True)
    assert window.analysis_expanded and window._analysis.maximumHeight() > 1000
    assert window._analysis._empty.isVisible()
    content = QLabel("analysis")
    window.set_analysis_widget(content)
    assert content.isVisible() and not window._analysis._empty.isVisible()
    window.expand_analysis(False)
    assert not content.isVisible()
    window.set_analysis_widget(None)
    assert content.parent() is None and window._analysis.widget is None
    window._analysis._toggle.click()
    assert window.analysis_expanded


def test_add_and_remove_nodes_update_tree_and_project(window):
    seen = []
    window.project_changed.connect(seen.append)
    folder = Folder("F")
    window.add_nodes(None, [folder])
    book = Book("B")
    window.add_nodes(folder, [book])
    assert window.project.root.children == [folder] and folder.children == [book]
    assert window._tree_items[book.id].parent() is window._tree_items[folder.id]
    window.remove_nodes([folder])
    assert window.project.root.children == [] and window._tree.topLevelItem(0).childCount() == 0
    assert folder.id not in window._tree_items and book.id not in window._tree_items
    assert len(seen) == 3
    with pytest.raises(ValueError):
        window.add_nodes(folder, [Book("X")])


def test_push_add_nodes_is_one_undo_step(window):
    window.register_editor("book", lambda item, win: QLabel("b"))
    first, second = Book("One"), Book("Two")
    window.push_add_nodes([first, second], "Add books")
    assert window.undo_stack.count() == 1 and window.undo_stack.undoText() == "Add books"
    assert window._tree.currentItem() is window._tree_items[first.id]
    window.open_item(first)
    window.undo_stack.undo()
    assert window.project.root.children == [] and window._tabs.count() == 0
    window.undo_stack.redo()
    # Items do not lie right under the project, so the same step made a folder for them.
    folder, = window.project.root.children
    assert isinstance(folder, Folder) and folder.name == "Folder 1" and folder.children == [first, second]


def test_new_item_undo_removes_item_and_tab(window):
    window.register_editor("graph", lambda item, win: QLabel("g"))
    node = window.new_item("graph")
    assert window._tabs.count() == 1
    window.undo_stack.undo()
    assert node not in list(iter_nodes(window.project.root)) and window._tabs.count() == 0
    assert node.id not in window._tree_items


def test_undo_to_saved_state_clears_modified_mark(window, tmp_path):
    window.new_item("note")
    assert window.save_project(tmp_path / "s.xyp")
    assert not window.isWindowModified()
    window.new_item("note")
    assert window.isWindowModified()
    window.undo_stack.undo()
    assert not window.isWindowModified()
    window.undo_stack.redo()
    assert window.isWindowModified()
    window.mark_modified(False)
    window.mark_modified()
    assert window.isWindowModified()


# Tab split 2 x 2

def open_books(window, n):
    return [window.open_item(window.new_item("book")) for _ in range(n)]


def test_drop_edge_and_zone():
    from PySide6.QtCore import QPoint, QSize
    from xyplane.ui.mainwindow import drop_edge, drop_zone
    size = QSize(400, 300)
    assert drop_edge(size, QPoint(10, 150), 30) == "left"
    assert drop_edge(size, QPoint(395, 150), 30) == "right"
    assert drop_edge(size, QPoint(200, 40), 30) == "top"
    assert drop_edge(size, QPoint(200, 295), 30) == "bottom"
    assert drop_edge(size, QPoint(200, 150), 30) == "center"
    assert drop_edge(size, QPoint(5, 10), 30) == "center"
    assert drop_zone("left", size).width() == 200 and drop_zone("center", size).height() == 300


def test_tab_dropped_on_edges_builds_a_2x2_grid(window):
    w = open_books(window, 5)
    a = window.tab_areas[0]
    assert window.drop_tab(w[4], a, "right")
    assert window.split_orientation == Qt.Horizontal and len(window.tab_areas) == 2
    left, right = window.tab_areas
    assert window.drop_tab(w[3], left, "bottom")
    assert len(window.tab_areas) == 3
    assert window.drop_tab(w[2], right, "top")
    assert len(window.tab_areas) == 4
    areas = window.tab_areas
    assert [x.count() for x in areas] == [2, 1, 1, 1] or sorted(x.count() for x in areas) == [1, 1, 1, 2]
    assert not window.drop_tab(w[0], areas[0], "left")
    assert len(window.tab_areas) == 4
    assert not window.can_drop_tab(w[0], areas[0], "bottom")


def test_no_third_area_in_one_row(window):
    w = open_books(window, 3)
    window.drop_tab(w[2], window.tab_areas[0], "right")
    first = window.tab_areas[0]
    assert not window.can_drop_tab(w[0], first, "right")
    assert not window.split_tab(w[0], "left")
    assert len(window.tab_areas) == 2


def test_drag_a_tab_to_another_area_and_collapse(window):
    w = open_books(window, 3)
    window.drop_tab(w[2], window.tab_areas[0], "right")
    first, second = window.tab_areas
    assert window.drop_tab(w[0], second, "center")
    assert second.indexOf(w[0]) >= 0 and first.count() == 1
    assert not window.drop_tab(w[0], second, "center")
    assert window.drop_tab(w[1], second, "center")
    QApplication.processEvents()
    assert len(window.tab_areas) == 1 and window.tab_areas[0].count() == 3


def test_split_areas_get_half_the_space(window):
    window.resize(1200, 800)
    QApplication.processEvents()
    w = open_books(window, 4)
    assert window.drop_tab(w[3], window.tab_areas[0], "right")
    QApplication.processEvents()
    first, second = window.tab_areas
    assert 0.4 <= second.width() / (first.width() + second.width()) <= 0.6
    assert window.drop_tab(w[2], first, "bottom")
    QApplication.processEvents()
    top, bottom = window.tab_areas[0], window.tab_areas[1]
    assert 0.4 <= bottom.height() / (top.height() + bottom.height()) <= 0.6
    assert 0.4 <= second.width() / (first.width() + second.width()) <= 0.6


def test_parent_folder_and_next_name(window):
    folder = Folder("F")
    window.add_nodes(None, [folder])
    book = Book("Book 1")
    window.add_nodes(folder, [book])
    assert window.parent_folder(book) is folder
    assert window.parent_folder(folder) is window.project.root
    assert window.parent_folder(window.project.root) is None
    assert window.next_name("Book") == "Book 2"
    window.add_nodes(None, [Folder("Graph 7"), Folder("Graph ²"), Folder("Graph 7x")])
    assert window.next_name("Graph") == "Graph 8"


def test_collapse_in_2x2_keeps_the_rest(window):
    w = open_books(window, 4)
    window.drop_tab(w[3], window.tab_areas[0], "right")
    window.drop_tab(w[2], window.tab_areas[0], "bottom")
    window.drop_tab(w[1], window.tab_areas[2], "bottom")
    assert len(window.tab_areas) == 4
    window.close_item(window.project.root.children[0].children[1])
    areas = window.tab_areas
    assert len(areas) == 3 and sum(a.count() for a in areas) == 3
    window.close_split()
    assert len(window.tab_areas) == 1 and window.tab_areas[0].count() == 3


def test_move_to_other_side_cycles_through_four_areas(window):
    w = open_books(window, 4)
    window.drop_tab(w[3], window.tab_areas[0], "right")
    window.drop_tab(w[2], window.tab_areas[0], "bottom")
    window.drop_tab(w[1], window.tab_areas[2], "bottom")
    areas = window.tab_areas
    assert [a.count() for a in areas] == [1, 1, 1, 1]
    assert window.move_tab_to_other_side(w[0]) is True
    assert areas[1].indexOf(w[0]) >= 0
    assert window.move_tab_to_other_side(w[1]) is True
    assert window.tab_areas[0].indexOf(w[1]) >= 0 or len(window.tab_areas) < 4


def test_tab_drop_signal_and_shield(window):
    from PySide6.QtCore import QMimeData, QPointF
    from PySide6.QtGui import QDropEvent
    from xyplane.ui.mainwindow import TAB_MIME
    nodes = [window.new_item("book") for _ in range(2)]
    w = [window.open_item(n) for n in nodes]
    area = window.tab_areas[0]
    area.arm_drop(True)
    mime = QMimeData()
    mime.setData(TAB_MIME, nodes[1].id.encode())
    event = QDropEvent(QPointF(area.width() - 5, area.height() / 2 + 20), Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
    area._shield.dropEvent(event)
    area.arm_drop(False)
    assert len(window.tab_areas) == 2 and window.tab_areas[1].indexOf(w[1]) >= 0


# Overview and tree numbers

def test_toolbar_buttons_are_kit_buttons_and_labels_are_not_cut(window):
    from xyplane.ui import kit
    save = window.add_to_toolbar("file.save")
    assert isinstance(save, CommandButton)
    assert (save.width(), save.height()) == (32, 32)
    assert save.look == kit.toolbar_button("").look
    overview = window._toolbar_buttons["view.overview"]
    assert overview.height() == 32 and overview.look == kit.overview_toggle().look
    # A module may set a width that is too small for the text; the label must still fit.
    window.commands.register(Command("test.wide", "Save as board", "Save", "", "tip", lambda: None))
    wide = window.add_to_toolbar("test.wide")
    wide.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    wide.setFixedWidth(wide.fontMetrics().horizontalAdvance(wide.text()) + 44)
    assert wide.width() >= wide.sizeHint().width()
    assert wide.look == kit.tool_text_button("").look


def test_toolbar_separators_never_double_or_sit_at_an_edge(window):
    from xyplane.ui import kit
    window.commands.register(Command("test.a", "A", "Save", "", "tip", lambda: None))
    window.add_toolbar_separator("book")
    window.add_toolbar_separator()
    window.add_to_toolbar("test.a", "book")
    window.add_toolbar_separator("book")
    window.register_editor("note", lambda item, win: QLabel("note"))
    window.new_item("note")
    QApplication.processEvents()
    visible = [a for a in window._toolbar.actions() if a.isVisible()]
    kinds = ["sep" if isinstance(window._toolbar.widgetForAction(a), kit.VSeparator) else "btn" for a in visible]
    assert kinds[0] == "btn" and kinds[-1] == "btn"
    assert all(not (x == y == "sep") for x, y in zip(kinds, kinds[1:]))


def test_side_panel_headers_are_kit_headers(window):
    from xyplane.ui import kit
    for panel in (window._project_panel, window._assistant, window._analysis, window._properties):
        assert isinstance(panel.header, kit.PanelHeader) and panel.header.height() == 32
    assert window._analysis.header.fold is window._analysis._toggle
    window._analysis._toggle.click()
    assert not window._analysis.collapsed and window._analysis._toggle.isChecked()
    window._analysis._toggle.click()
    assert window._analysis.collapsed and not window._analysis._toggle.isChecked()
    buttons = window._project_panel.add_buttons
    assert [b.command.id for b in buttons] == [
        "file.new_folder", "file.new_book", "file.new_graph", "file.new_board"]
    header =window._project_panel.header
    xs = [b.mapTo(header, QPoint(0, 0)).x() for b in buttons]
    assert all(x2 - x1 == b.width() for x1, x2, b in zip(xs, xs[1:], buttons))
    assert header.width() - (xs[-1] + buttons[-1].width()) == 8


def test_menu_row_history_buttons_and_search_box_follow_the_design(window):
    from PySide6.QtWidgets import QPushButton
    row = window.menuWidget()
    undo, redo = [b for b in row.findChildren(CommandButton) if b.command.id in ("edit.undo", "edit.redo")]
    assert (undo.width(), undo.height()) == (24, 24) and undo.iconSize().width() == 18
    search = row.findChild(QPushButton, "SearchButton")
    assert (search.width(), search.height()) == (280, 22)


def test_overview_button_is_a_toggle_after_the_file_buttons(window):
    action = window.commands.action("view.overview")
    assert action.isCheckable() and not action.isChecked()
    assert not action.isEnabled()
    assert not window.set_overview(True) and not window.overview_active
    buttons = [window._toolbar.widgetForAction(a) for a in window._toolbar.actions()]
    commands = [b.command.id for b in buttons if isinstance(b, CommandButton)]
    # New Book (and Import, when the import module is installed) come between Save and Overview.
    assert commands[:5] == ["file.new", "file.open", "file.save", "file.new_book", "view.overview"]


def test_overview_uses_the_registered_workspace(window):
    made = []

    def factory(win):
        made.append(win)
        label = QLabel("overview")
        label.editor_kind = "board"
        return label

    window.register_overview(factory)
    action = window.commands.action("view.overview")
    assert action.isEnabled()
    book = window.open_item(window.new_item("book"))
    seen = []
    window.current_editor_changed.connect(seen.append)
    assert window.set_overview(True) and action.isChecked()
    assert window.current_editor() is window._overview and seen == [window._overview]
    assert window._center.currentWidget() is window._overview
    assert window.set_overview(True) and len(seen) == 1
    action.trigger()
    assert not window.overview_active and not action.isChecked()
    assert window.current_editor() is book and seen[-1] is book and window._center.currentWidget() is window._tab_split
    window.set_overview(True)
    window.mark_modified(False)
    window._set_project(Project(), None)
    assert not window.overview_active and len(made) == 1
    assert window._overview is None
    window.set_overview(True)
    assert len(made) == 2 and window._overview is not None


def test_overview_has_its_own_undo_stack_for_undo_and_redo(window):
    from PySide6.QtGui import QUndoStack

    class Step(QUndoCommand):
        def __init__(self, log):
            super().__init__("step")
            self.log = log

        def redo(self):
            self.log.append("redo")

        def undo(self):
            self.log.append("undo")

    def factory(win):
        label = QLabel("overview")
        label.editor_kind = "board"
        label.undo_stack = QUndoStack(label)
        label.undo_stack.canUndoChanged.connect(lambda _: win.commands.refresh())
        label.undo_stack.canRedoChanged.connect(lambda _: win.commands.refresh())
        return label

    window.register_overview(factory)
    window.set_overview(True)
    stack = window._overview.undo_stack
    assert window.active_undo_stack is stack
    log = []
    stack.push(Step(log))
    assert not window.isWindowModified() and window.commands.get("edit.undo").is_enabled()
    window.commands.action("edit.undo").trigger()
    assert log == ["redo", "undo"] and not stack.canUndo()
    window.set_overview(False)
    assert window.active_undo_stack is window.undo_stack
    assert not window.commands.get("edit.undo").is_enabled()
    window.set_overview(True)
    assert window.commands.get("edit.redo").is_enabled()


def test_tree_badges_put_a_number_left_of_the_icon_without_moving_rows(window):
    from xyplane.ui import mainwindow as mw
    graph = window.new_item("graph")
    book = window.new_item("book")
    tree = window._tree
    QApplication.processEvents()
    item = window._tree_items[graph.id]
    before = [tree.icon_rect(window._tree_items[n.id]).left() for n in (graph, book)]
    window.set_tree_badges({graph.id: (2, True)})
    QApplication.processEvents()
    assert tree.iconSize().width() == 16
    assert [tree.icon_rect(window._tree_items[n.id]).left() for n in (graph, book)] == before
    image = tree.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    x = tree.icon_rect(item).left() - mw.BADGE_GAP_PX - mw.BADGE_PX // 2
    y = tree.visualItemRect(item).center().y()
    assert image.pixelColor(int(x * ratio), int((y - 5) * ratio)).name().upper() == theme.ORANGE.upper()
    window.set_tree_badges(None)
    assert tree.badges == {}


# Detached windows

class FakeEditor(QLabel):
    def __init__(self, kind, text="editor"):
        super().__init__(text)
        self.editor_kind = kind
        self.props = QLabel(f"props {text}")

    def properties_widget(self):
        return self.props


@pytest.fixture
def kinds_window(window):
    for kind in ("book", "graph", "note"):
        window.register_editor(kind, lambda item, win, k=kind: FakeEditor(k, item.name))
    return window


def activate(win):
    QApplication.sendEvent(win, QEvent(QEvent.WindowActivate))


def test_tab_menu_moves_the_tab_to_a_new_window(kinds_window):
    window = kinds_window
    a, b = open_books(window, 2)
    menu = window.tab_menu(window._tabs, 0)
    next(x for x in menu.actions() if x.text() == "Move to new window").trigger()
    [win] = window.detached_windows
    assert win.editor is a and window._tabs.count() == 1 and window._tabs.widget(0) is b
    assert win.isVisible() and win.windowTitle() == "Book 1 - XYplane"
    assert sorted(window.open_items()) == sorted(n.id for n in window.project.root.children[0].children)
    assert window.detach_tab(a) is None


def test_detached_window_is_current_editor_and_owns_properties(kinds_window):
    window = kinds_window
    a, b = open_books(window, 2)
    assert window._properties.widget is b.props
    win = window.detach_tab(b)
    assert window.current_editor() is b
    assert win.properties.widget is b.props and window._properties.widget is a.props
    assert win.centralWidget().isAncestorOf(b) and b.isVisible()
    seen = []
    window.current_editor_changed.connect(seen.append)
    window._set_active(window._tabs)
    assert window.current_editor() is a and seen[-1] is a and window._properties.widget is a.props
    activate(win)
    assert window.current_editor() is b and seen[-1] is b
    assert window.commands.get("window.return").is_enabled()
    assert not window.commands.get("window.detach").is_enabled()


def test_detached_window_toolbar_follows_its_editor_kind(kinds_window):
    window = kinds_window
    window.commands.register(Command("test.book", "B", "", "", "", lambda: None))
    window.commands.register(Command("test.graph", "G", "", "", "", lambda: None))
    window.add_to_toolbar("test.book", "book")
    window.add_to_toolbar("test.graph", "graph")
    book = window.open_item(window.new_item("book"))
    window.open_item(window.new_item("graph"))
    win = window.detach_tab(book)
    buttons = {b.command.text: act.isVisible() for act in win.toolbar.actions()
               if isinstance(b := win.toolbar.widgetForAction(act), CommandButton)}
    assert buttons["B"] and not buttons["G"]
    assert win.return_button.text() == "Return to main window"
    # The main toolbar follows the current editor, which is the detached one now.
    assert window._kind_toolbar_actions["book"][0].isVisible()
    window._set_active(window._tabs)
    assert window._kind_toolbar_actions["graph"][0].isVisible()
    assert not window._kind_toolbar_actions["book"][0].isVisible()


def test_return_to_main_and_closing_the_window_bring_the_tab_back(kinds_window):
    window = kinds_window
    a, b = open_books(window, 2)
    win = window.detach_tab(a)
    assert window.return_to_main(win)
    assert window.detached_windows == [] and window._tabs.count() == 2
    assert window._tabs.tabText(window._tabs.indexOf(a)) == "Book 1"
    assert window.current_editor() is a and window._properties.widget is a.props
    win = window.detach_tab(a)
    win.close()
    assert window.detached_windows == [] and window._tabs.indexOf(a) >= 0
    assert not window.return_to_main()
    window.detach_tab(b)
    assert window.return_to_main()
    assert window._tabs.count() == 2


def test_detaching_the_last_tab_leaves_an_empty_center(kinds_window):
    window = kinds_window
    [a] = open_books(window, 1)
    window.detach_tab(a)
    assert window._tabs.count() == 0 and window._center.currentIndex() == 0
    assert window.current_editor() is a
    window.return_to_main(a)
    assert window._tabs.count() == 1 and window._center.currentIndex() == 1


def test_opening_a_detached_item_raises_its_window(kinds_window):
    window = kinds_window
    node = window.new_item("book")
    editor = window.open_item(node)
    win = window.detach_tab(editor)
    window._set_active(window._tabs)
    assert window.open_item(node) is editor
    assert window.current_editor() is editor and window._tabs.count() == 0
    other = window.open_item(window.new_item("book"))
    assert window.current_editor() is other and win.isVisible()


def test_drop_outside_the_window_detaches(kinds_window):
    from PySide6.QtCore import QPoint
    window = kinds_window
    a, b = open_books(window, 2)
    assert window.can_drop_tab(a, None, "window")
    assert not window.drop_tab_outside(a, window.frameGeometry().center())
    assert not window.detached_windows
    assert window.drop_tab_outside(a, QPoint(-3000, -2000))
    [win] = window.detached_windows
    assert win.editor is a and win.pos().x() < -2900
    # A point inside a detached window is not outside.
    assert not window.drop_tab_outside(b, win.frameGeometry().center())
    assert not window.can_drop_tab(a, None, "window")


def test_detach_works_with_split_areas(kinds_window):
    window = kinds_window
    w = open_books(window, 4)
    window.drop_tab(w[3], window.tab_areas[0], "right")
    window.drop_tab(w[2], window.tab_areas[0], "bottom")
    assert len(window.tab_areas) == 3
    assert window.detach_tab(w[3]) is not None
    assert len(window.tab_areas) == 2 and sum(a.count() for a in window.tab_areas) == 3
    assert window.detach_tab(w[2]) is not None
    window.return_to_main(w[3])
    window.return_to_main(w[2])
    assert sum(a.count() for a in window.tab_areas) == 4
    assert window.drop_tab(w[3], window.tab_areas[0], "right")
    assert sum(a.count() for a in window.tab_areas) == 4 and window.current_editor() is w[3]


def test_open_project_closes_detached_windows(kinds_window, tmp_path):
    window = kinds_window
    window.save_project(tmp_path / "p.xyp")
    win = window.detach_tab(open_books(window, 1)[0])
    window.mark_modified(False)
    assert window.open_project(tmp_path / "p.xyp")
    assert window.detached_windows == [] and not win.isVisible()


def test_deleting_the_item_closes_its_detached_window(kinds_window):
    window = kinds_window
    node = window.new_item("book")
    win = window.detach_tab(window.open_item(node))
    assert window.push_remove_nodes([node]) == [node]
    assert window.detached_windows == [] and not win.isVisible()
    assert window.open_items() == [] and window.current_editor() is None
    window.undo_stack.undo()
    assert [w.editor.editor_kind for w in window.detached_windows] == ["book"]
    assert window.current_editor() is window.detached_windows[0].editor


def test_main_window_close_closes_detached_windows(qapp):
    w = MainWindow()
    w.register_editor("book", lambda item, win: FakeEditor("book", item.name))
    w.show()
    win = w.detach_tab(w.open_item(w.new_item("book")))
    w.setWindowModified(False)
    w.close()
    assert w.detached_windows == [] and not win.isVisible()


# Delete with undo

def names_in(folder):
    return [n.name for n in folder.children]


def test_delete_undo_puts_nodes_back_at_their_place_and_tabs_back(kinds_window):
    window = kinds_window
    folder = Folder("F")
    window.add_nodes(None, [Book("A"), folder, Book("C")])
    inner = [Book("F1"), Book("F2")]
    window.add_nodes(folder, inner)
    a, _, c = window.project.root.children
    window.open_item(a)
    window.open_item(inner[1])
    window.open_item(c)
    assert window.push_remove_nodes([inner[0]]) == [inner[0]]
    assert names_in(folder) == ["F2"] and window._tabs.count() == 3
    window.undo_stack.undo()
    assert names_in(folder) == ["F1", "F2"]
    assert window._tree_items[folder.id].child(0) is window._tree_items[inner[0].id]
    window.undo_stack.clear()
    seen = []
    window.project_changed.connect(seen.append)
    assert window.delete_items([a, folder])
    project_item = window._tree.topLevelItem(0)
    assert names_in(window.project.root) == ["C"] and project_item.childCount() == 1
    assert window.open_items() == [c.id]
    assert window.undo_stack.count() == 1 and window.undo_stack.undoText() == "Delete 2 items"
    window.undo_stack.undo()
    assert names_in(window.project.root) == ["A", "F", "C"] and names_in(folder) == ["F1", "F2"]
    assert [project_item.child(i).text(0) for i in range(3)] == ["A", "F", "C"]
    assert window._tree_items[folder.id].childCount() == 2
    assert sorted(window.open_items()) == sorted([a.id, inner[1].id, c.id])
    assert sorted(window._tabs.tabText(i) for i in range(window._tabs.count())) == ["A", "C", "F2"]
    assert seen and seen[-1] is window.project
    window.undo_stack.redo()
    assert names_in(window.project.root) == ["C"] and window.open_items() == [c.id]
    window.undo_stack.undo()
    assert window._tabs.count() == 3


def test_delete_undo_restores_tab_area_and_detached_window(kinds_window):
    window = kinds_window
    w = open_books(window, 4)
    nodes = list(window.project.root.children[0].children)
    window.drop_tab(w[3], window.tab_areas[0], "right")
    window.detach_tab(w[1])
    first, second = window.tab_areas
    assert [first.indexOf(w[0]), first.indexOf(w[2]), second.indexOf(w[3])] == [0, 1, 0]
    window.delete_items([nodes[0], nodes[1], nodes[3]])
    assert window.detached_windows == [] and len(window.tab_areas) == 1
    window.undo_stack.undo()
    assert [w.node_id for w in window.detached_windows] == [nodes[1].id]
    # The second area is gone; its tab joins the active area behind the others.
    [area] = window.tab_areas
    assert [area.tabText(i) for i in range(area.count())] == ["Book 1", "Book 3", "Book 4"]


def overview_factory(win):
    from PySide6.QtGui import QUndoStack
    label = QLabel("overview")
    label.editor_kind = "board"
    label.undo_stack = QUndoStack(label)
    label.undo_stack.canUndoChanged.connect(lambda _: win.commands.refresh())
    label.undo_stack.canRedoChanged.connect(lambda _: win.commands.refresh())
    return label


def test_detached_window_uses_the_project_undo_stack_while_overview_is_on(kinds_window):
    window = kinds_window
    a, b = open_books(window, 2)
    window.register_overview(overview_factory)
    window.set_overview(True)
    assert window.active_undo_stack is window._overview.undo_stack
    win = window.detach_tab(b)
    assert window.overview_active and window.active_undo_stack is window.undo_stack
    window.push_add_nodes([Book("Extra")], "Add Extra")
    assert window.overview_active
    activate(win)
    assert window.active_undo_stack is window.undo_stack
    assert window.commands.get("edit.undo").is_enabled()
    window.commands.action("edit.undo").trigger()
    assert not any(n.name == "Extra" for n in iter_nodes(window.project.root))
    assert window.commands.get("edit.redo").is_enabled()
    window._set_active(window._tabs)
    assert window.active_undo_stack is window._overview.undo_stack
    assert not window.commands.get("edit.redo").is_enabled()


def test_activating_the_main_window_keeps_the_detached_editor_current(kinds_window):
    from PySide6.QtWidgets import QLineEdit
    window = kinds_window
    a, b = open_books(window, 2)
    win = window.detach_tab(b)
    field = QLineEdit()
    window.set_analysis_widget(field)
    QApplication.sendEvent(window, QEvent(QEvent.ActivationChange))
    window._on_focus_changed(None, field)
    assert window.current_editor() is b
    window._on_focus_changed(None, window.statusBar())
    assert window.current_editor() is b
    # The tab bar and the editor of the main window bring the main tabs back.
    window._on_focus_changed(None, a)
    assert window.current_editor() is a
    activate(win)
    assert window.current_editor() is b
    window._set_active(window._tabs)
    assert window.current_editor() is a
    window.set_analysis_widget(None)


def test_showing_main_window_items_raises_the_main_window(kinds_window, monkeypatch):
    window = kinds_window
    a, b = open_books(window, 2)
    window.register_overview(overview_factory)
    window.detach_tab(b)
    calls = []
    monkeypatch.setattr(window, "raise_", lambda: calls.append("raise"))
    monkeypatch.setattr(window, "activateWindow", lambda: calls.append("activate"))
    window.set_overview(True)
    assert calls == ["raise", "activate"]
    calls.clear()
    window.set_overview(True)
    assert calls == []
    window.open_item(window.project.root.children[0].children[0])
    assert calls[:2] == ["raise", "activate"] and window.current_editor() is a
    calls.clear()
    window.open_item(window.project.root.children[0].children[1])
    assert calls == [] and window.current_editor() is b


def test_deleting_with_overview_on_can_be_undone_with_undo(kinds_window):
    window = kinds_window
    open_books(window, 2)
    window.register_overview(overview_factory)
    window.set_overview(True)
    folder = window.project.root.children[0]
    node = folder.children[1]
    assert window.delete_items([node])
    assert not window.overview_active and window.active_undo_stack is window.undo_stack
    assert window.commands.get("edit.undo").is_enabled()
    window.commands.action("edit.undo").trigger()
    assert node in folder.children


def test_tab_drag_cancel_is_told_from_a_drop_outside():
    from xyplane.ui.mainwindow import tab_drag_cancelled
    assert tab_drag_cancelled(True, Qt.NoButton)
    assert tab_drag_cancelled(False, Qt.LeftButton)
    assert not tab_drag_cancelled(False, Qt.NoButton)
    assert not tab_drag_cancelled(False, Qt.RightButton)


@pytest.mark.parametrize("escape, detached", [(True, False), (False, True)])
def test_escape_in_a_tab_drag_does_not_detach(kinds_window, monkeypatch, escape, detached):
    from xyplane.ui import mainwindow as mw

    class FakeDrag:
        def __init__(self, *_):
            pass

        def setMimeData(self, *_):
            pass

        def setPixmap(self, *_):
            pass

        def exec(self, *_):
            return Qt.IgnoreAction

    window = kinds_window
    open_books(window, 2)
    seen = []
    monkeypatch.setattr(mw, "QDrag", FakeDrag)
    monkeypatch.setattr(mw, "_escape_pressed", lambda: escape)
    monkeypatch.setattr(window, "drop_tab_outside", lambda w, pos: seen.append(w))
    window._drag_tab(window._tabs, 0)
    assert bool(seen) is detached


def test_delete_undo_keeps_the_current_tab_and_the_overview(kinds_window):
    window = kinds_window
    w = open_books(window, 3)
    nodes = list(window.project.root.children[0].children)
    window._tabs.setCurrentWidget(w[0])
    window.delete_items([nodes[2]])
    window.undo_stack.undo()
    assert window._tabs.count() == 3 and window.current_editor() is w[0]
    window.register_overview(overview_factory)
    window.delete_items([nodes[1]])
    window.set_overview(True)
    window.undo_stack.undo()
    assert window.overview_active and window.current_editor() is window._overview
    assert window._tabs.count() == 3
    window.set_overview(False)
    win = window.detach_tab(w[0])
    window.delete_items([nodes[2]])
    window.undo_stack.undo()
    assert window.current_editor() is w[0] and window._active_detached is win


def test_delete_items_leaves_out_items_inside_a_deleted_folder(kinds_window):
    window = kinds_window
    folder, book = Folder("F"), Book("B")
    window.add_nodes(None, [folder])
    window.add_nodes(folder, [book])
    assert window.top_level_nodes([book, folder]) == [folder]
    assert window.delete_items([book, folder])
    window.undo_stack.undo()
    assert folder.children == [book] and window._tree_items[book.id].parent() is window._tree_items[folder.id]
    assert not window.delete_items([])


def test_delete_key_and_context_menu_use_the_undo_stack(kinds_window):
    from PySide6.QtGui import QKeyEvent
    window = kinds_window
    a, b = Book("A"), Book("B")
    window.add_nodes(None, [a, b])
    assert not window.commands.get("tree.delete").is_enabled()
    window._tree.selectAll()
    assert window.commands.get("tree.delete").is_enabled()
    QApplication.sendEvent(window._tree, QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))
    assert window.project.root.children == [] and window.undo_stack.undoText() == "Delete 2 items"
    window.undo_stack.undo()
    assert window.project.root.children == [a, b]
    window._tree.clearSelection()
    window._tree_menu(window._tree.visualItemRect(window._tree_items[b.id]).center())
    window.commands.run("tree.delete")
    assert window.project.root.children == [a] and window.undo_stack.undoText() == "Delete B"


def data_window(*, analyses=False):
    import numpy as np
    from xyplane.model import Column, Sheet
    from xyplane.ui import analysis, graph, sheet
    x = np.arange(1.0, 11.0)
    book = Book("Data", [Sheet("S", [Column("A", x, role="X"), Column("D", 5 * np.exp(-x / 4) + 1)])])
    w = MainWindow(Project(Folder("Project", [Folder("Folder 1", [book])])))
    sheet.install(w)
    graph.install(w)
    if analyses:
        analysis.install(w)
    w.show()
    return w, book


def test_deleting_a_book_lists_the_graphs_that_use_it(qapp):
    from xyplane.model import Graph
    from xyplane.ui import graph
    w, book = data_window()
    try:
        sh = book.sheets[0]
        folder = w.project.root.children[0]
        g1 = graph.create_graph(w, book, sh, list(sh.columns), "line")
        g2 = graph.create_graph(w, book, sh, list(sh.columns), "line")
        w.add_nodes(folder, [Graph("Loose", {"series": [{"y": "D", "book": "other"}]})])
        assert [g.name for g in graphs_using_book(w.project, book)] == [g1.name, g2.name]
        assert [g.name for g in graphs_using_book(w.project, book, ignore=[g1])] == [g2.name]
        asked = []
        w._confirm_delete = lambda used: asked.append(used) or False
        assert not w.delete_items([book])
        assert asked == [{"Data": [g1.name, g2.name]}] and book in folder.children
        w._confirm_delete = lambda used: asked.append(used) or True
        count = w.undo_stack.count()
        assert w.delete_items([book])
        assert book not in folder.children and w.undo_stack.count() == count + 1
        w.undo_stack.undo()
        assert book in folder.children
        # Deleting the graphs together with the book needs no question.
        asked.clear()
        assert w.delete_items([book, g1, g2])
        assert asked == []
        w.undo_stack.undo()
        assert names_in(folder)[:3] == ["Data", g1.name, g2.name]
    finally:
        w.setWindowModified(False)
        w.close()


def test_delete_undo_brings_back_the_source_line_of_a_result(qapp):
    from xyplane.ui import analysis, graph
    w, book = data_window(analyses=True)
    try:
        sh = book.sheets[0]
        g = graph.create_graph(w, book, sh, list(sh.columns), "line")
        out = analysis.execute(w, "fit.nl", analysis.source_from_window(w), params={"model": "ExpDec1"})
        assert out.sheet.origin["owner"] == g.id
        editor = w.open_item(book)
        editor.sheet_index = book.sheets.index(out.sheet)
        editor.after_restore()
        w.open_item(g)
        assert editor.source_label.text().startswith("From ")
        folder = w.project.root.children[0]
        index = folder.children.index(g)
        assert w.delete_items([g])
        assert editor.source_label.text() == "Source deleted" and out.sheet in book.sheets
        assert g.id not in w.open_items()
        w.undo_stack.undo()
        assert folder.children.index(g) == index and g.id in w.open_items()
        assert editor.source_label.text().startswith("From ") and editor.source_button.isEnabled()
        w.undo_stack.redo()
        assert editor.source_label.text() == "Source deleted"
        w.undo_stack.undo()
        assert editor.source_label.text().startswith("From ")
    finally:
        w.setWindowModified(False)
        w.close()


def test_build_window_opens_starter_project_tree_and_book(qapp):
    from xyplane.app import build_window
    from xyplane.ui.sheet import HEADER_ROWS, MIN_DATA_ROWS, SheetEditor

    w = build_window()
    try:
        assert not w.isWindowModified() and w.undo_stack.isClean()
        p_item = w._tree.topLevelItem(0)
        assert w._tree.topLevelItemCount() == 1 and p_item.data(0, Qt.UserRole) is w.project.root
        assert p_item.text(0) == "Untitled" and p_item.isExpanded()
        f_item = p_item.child(0)
        assert f_item is not None and f_item.text(0) == "Folder 1" and f_item.isExpanded()
        b_item = f_item.child(0)
        assert b_item is not None and b_item.text(0) == "Book 1"
        assert w._tree.currentItem() is b_item
        editor = w.current_editor()
        assert isinstance(editor, SheetEditor) and editor.book.name == "Book 1"
        assert editor.model.rowCount() >= HEADER_ROWS + MIN_DATA_ROWS
    finally:
        w.setWindowModified(False)
        w.close()


def test_tree_context_menu_actions_by_target(kinds_window):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu

    window = kinds_window
    folder = Folder("Run 1")
    book = Book("Data")
    folder.children.append(book)
    window.add_nodes(None, [folder])

    def menu_labels(pos):
        before = set(window.findChildren(QMenu))
        window._tree_menu(pos)
        created = [m for m in window.findChildren(QMenu) if m not in before and m.parent() is window]
        assert created
        m = created[-1]
        labels = [a.text() for a in m.actions() if not a.isSeparator()]
        m.close()
        return labels

    f_pos = window._tree.visualItemRect(window._tree_items[folder.id]).center()
    assert menu_labels(f_pos) == ["New", "Rename", "Duplicate", "Delete"]

    b_pos = window._tree.visualItemRect(window._tree_items[book.id]).center()
    assert menu_labels(b_pos) == ["Open", "Rename", "Duplicate", "Delete"]

    empty_pos = QPoint(4, window._tree.viewport().height() - 4)
    if window._tree.itemAt(empty_pos) is None:
        assert menu_labels(empty_pos) == ["New Folder", "New Book", "New Graph", "New Board", "New Note"]


def test_rename_and_duplicate_items_with_undo_and_redo(kinds_window):
    from PySide6.QtGui import QKeyEvent
    import numpy as np
    from xyplane.model import Column, Sheet

    window = kinds_window
    book = Book("Data", [Sheet("S1", [Column("A", np.array([1.0, 2.0]), role="X"),
                                     Column("B", np.array([3.0, 4.0]), role="Y")])])
    folder = Folder("Folder 1", [book])
    window.add_nodes(None, [folder])
    ed = window.open_item(book)
    assert window.rename_item(book, "Tensile")
    assert book.name == "Tensile"
    assert window._tree_items[book.id].text(0) == "Tensile"
    assert window._tabs.tabText(window._tabs.indexOf(ed)) == "Tensile"

    window.undo_stack.undo()
    assert book.name == "Data" and window._tree_items[book.id].text(0) == "Data"
    assert window._tabs.tabText(window._tabs.indexOf(ed)) == "Data"
    window.undo_stack.redo()
    assert book.name == "Tensile"

    # Duplicate Book: fresh IDs and independent column arrays, single Undo step.
    clones = window.duplicate_items([book])
    assert len(clones) == 1
    dup = clones[0]
    assert isinstance(dup, Book) and dup.id != book.id
    assert dup.sheets[0].columns[0].id != book.sheets[0].columns[0].id
    dup.sheets[0].columns[1].values[0] = 99.0
    assert book.sheets[0].columns[1].values[0] == 3.0
    window.undo_stack.undo()
    assert dup not in folder.children
    window.undo_stack.redo()
    assert dup in folder.children

    # F2 on a single selected item triggers rename.
    called = []
    window.rename_selected_item = lambda: called.append(True) or True
    window._tree.setCurrentItem(window._tree_items[book.id])
    QApplication.sendEvent(window._tree, QKeyEvent(QEvent.KeyPress, Qt.Key_F2, Qt.NoModifier))
    assert len(called) == 1


def test_tree_links_book_and_graph_rows(qapp):
    from xyplane.model import Graph

    w, book = data_window()
    try:
        other = Book("Other")
        g1 = Graph("G1", {"series": [{"book": book.name, "sheet": "S", "x": "A", "y": "D",
                                      "x_id": book.sheets[0].columns[0].id,
                                      "y_id": book.sheets[0].columns[1].id, "kind": "line", "style": {}}]})
        g2 = Graph("G2", {"series": []})
        w.add_nodes(None, [other, g1, g2])

        w._tree.setCurrentItem(w._tree_items[book.id])
        assert w._tree.links == [(book.id, [g1.id])]
        # Linked rows keep the plain background: only the selected row is tinted.
        assert all(i.background(0).style() == Qt.NoBrush for i in w._tree_items.values())

        w._tree.setCurrentItem(w._tree_items[g1.id])
        assert w._tree.links == [(g1.id, [book.id])]
        w._tree.setCurrentItem(w._tree_items[other.id])
        assert w._tree.links == []
    finally:
        w.setWindowModified(False)
        w.close()


def test_help_menu_contains_expected_entries(window):
    texts = [a.text() for a in window.menu("Help").actions() if not a.isSeparator()]
    assert texts == [
        "Documentation",
        "DOE & Reliability Guides…",
        "Keyboard Shortcuts",
        "Check for Updates",
        "Report a Problem",
        "Open Logs Folder",
        "Search commands",
        "About XYplane",
    ]


def test_detached_window_has_analysis_panel_and_status_bar_of_its_own(kinds_window):
    window = kinds_window
    a, b = open_books(window, 2)
    win = window.detach_tab(b)
    assert win.analysis is not window._analysis and win.analysis.collapsed
    assert win.statusBar() is not window.statusBar() and win.statusBar().height() == STATUS_BAR_HEIGHT
    content = QLabel("analysis")
    win.set_analysis_widget(content)
    win.expand_analysis(True)
    assert content.isVisible() and win.analysis.maximumHeight() > 1000
    assert window._analysis.widget is None and window._analysis.collapsed
    win.status_message("Detached hello", 0)
    assert win.statusBar().currentMessage() == "Detached hello" and window.statusBar().currentMessage() == ""
    window.status_message("For the current editor", 0)
    assert win.statusBar().currentMessage() == "For the current editor" and window.statusBar().currentMessage() == ""
    assert win.own_editor() is b and window.own_editor() is a
    window.return_to_main(win)
    window.status_message("Back", 0)
    assert window.statusBar().currentMessage() == "Back"


def test_new_items_go_into_the_working_folder_which_is_marked(qapp):
    from xyplane.model import Graph

    w, book = data_window()
    try:
        raw = Folder("Raw data", [Graph("G", {"series": []})])
        w.add_nodes(None, [raw])
        tree = w._tree
        tree.setCurrentItem(w._tree_items[raw.children[0].id])
        assert w.target_folder() is raw and tree.work_folder_id == raw.id
        # The working folder stays while nothing is selected, so new items keep one indent.
        w.set_overview(True) if w._overview_factory else tree.setCurrentItem(None)
        tree.clearSelection()
        assert w.target_folder() is raw
        w.new_item("note")
        assert len(raw.children) == 2
        tree.setCurrentItem(w._tree_items[book.id])
        book_folder = w.project.root.children[0]
        assert w.target_folder() is book_folder and tree.work_folder_id == book_folder.id
        # The project row at the top makes the root the working folder.
        tree.setCurrentItem(tree.topLevelItem(0))
        assert w.target_folder() is w.project.root and tree.work_folder_id is None
        tree.setCurrentItem(w._tree_items[raw.id])
        tree.empty_clicked.emit()
        assert w.target_folder() is w.project.root
    finally:
        w.setWindowModified(False)
        w.close()


def test_link_line_runs_left_of_the_item_icons_and_open_folders_show_open(qapp):
    from xyplane.model import Graph

    w, book = data_window()
    try:
        g = Graph("G", {"series": [{"book": book.name, "sheet": "S", "x": "A", "y": "D",
                                    "x_id": book.sheets[0].columns[0].id,
                                    "y_id": book.sheets[0].columns[1].id, "kind": "line", "style": {}}]})
        raw = Folder("Raw data", [])
        w.add_nodes(None, [raw])
        w.add_nodes(raw, [Book("B2"), g])
        tree, folder_item = w._tree, w._tree_items[raw.id]
        folder_item.setExpanded(True)
        assert folder_item.icon(0).cacheKey() != theme.icon("Folder").cacheKey()
        rows = [w._tree_items[n.id] for n in raw.children]
        x = tree.link_x(rows)
        # An item icon starts under the middle of its folder icon; the line sits between them and an arrow.
        folder_icon, item_icon = tree.icon_rect(folder_item), tree.icon_rect(rows[0])
        assert tree.indentation() == 8 and item_icon.left() == folder_icon.left() + folder_icon.width() // 2
        assert x == item_icon.left() - 4.5 and x > tree.arrow_right(rows[0])
        assert x > folder_icon.left() and tree.arrow_right(tree.topLevelItem(0)) >= 8
        folder_item.setExpanded(False)
        assert folder_item.icon(0).cacheKey() == w._tree_icon(raw).cacheKey()
    finally:
        w.setWindowModified(False)
        w.close()

# Moving items into another folder by dragging them in the tree

def test_drag_moves_items_into_another_folder_and_undo_puts_them_back(kinds_window):
    window = kinds_window
    f1, f2 = Folder("F1"), Folder("F2")
    window.add_nodes(None, [f1, f2])
    a, g, c = Book("A"), Graph("G"), Book("C")
    window.add_nodes(f1, [a, g, c])
    tab = window.open_item(g)
    window._on_nodes_dropped([g.id, c.id], f2)
    assert names_in(f1) == ["A"] and names_in(f2) == ["G", "C"]
    assert window._tree_items[g.id].parent() is window._tree_items[f2.id]
    # The open tab stays open and is the same tab.
    assert window._open[g.id] is tab and window.folder_of(g) is f2 and window.target_folder() is f2
    window.undo_stack.undo()
    assert names_in(f1) == ["A", "G", "C"] and names_in(f2) == []
    assert window._tree_items[f1.id].child(1) is window._tree_items[g.id] and window._open[g.id] is tab
    window.undo_stack.redo()
    assert names_in(f2) == ["G", "C"]


def test_a_folder_moves_with_its_items_but_never_into_itself(kinds_window):
    window = kinds_window
    outer, inner, other = Folder("Outer"), Folder("Inner"), Folder("Other")
    window.add_nodes(None, [outer, other])
    window.add_nodes(outer, [inner])
    book = Book("B")
    window.add_nodes(inner, [book])
    tree = window._tree
    assert not tree.can_move([outer.id], inner) and not tree.can_move([outer.id], outer)
    assert window.push_move_nodes([outer], inner) == []
    assert window.push_move_nodes([inner], other) == [inner]
    assert names_in(other) == ["Inner"] and window._tree_items[book.id].parent() is window._tree_items[inner.id]
    assert window._tree_items[inner.id].isExpanded()
    # A folder may go to the top; a book may not, since only folders lie right under the project.
    root = window.project.root
    assert tree.can_move([inner.id], root) and not tree.can_move([book.id], root)
    # Dropping where the items already are changes nothing.
    assert not tree.can_move([book.id], inner) and window.push_move_nodes([book], inner) == []


def test_drop_folder_is_the_folder_under_the_pointer_or_that_of_the_item(kinds_window, qapp):
    window = kinds_window
    folder = Folder("F")
    window.add_nodes(None, [folder])
    book = Book("B")
    window.add_nodes(folder, [book])
    qapp.processEvents()
    tree = window._tree
    assert tree.drop_folder(tree.visualItemRect(window._tree_items[folder.id]).center()) is folder
    assert tree.drop_folder(tree.visualItemRect(window._tree_items[book.id]).center()) is folder
    assert tree.drop_folder(QPoint(5, tree.viewport().height() - 2)) is window.project.root
