import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QUndoCommand
from PySide6.QtWidgets import QApplication, QLabel

from xyplane import xypfile
from xyplane.model import Book, Folder, Project
from xyplane.ui import theme
from xyplane.ui.commands import Command, CommandButton
from xyplane.ui.mainwindow import MainWindow, iter_nodes, kind_of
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


def test_tree_double_click_opens_item(window):
    window.register_editor("note", lambda item, win: QLabel("note"))
    node = window.new_item("note")
    window.close_item(node)
    assert window._tabs.count() == 0
    item = window._tree.topLevelItem(0)
    window._tree.itemDoubleClicked.emit(item, 0)
    assert window._tabs.count() == 1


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

    window.new_project()
    assert names(window.project) == []
    assert window.project_path is None
    assert window._tree.topLevelItemCount() == 0
    assert window._tabs.count() == 0

    assert window.open_project(path)
    assert names(window.project) == expected
    assert window._tree.topLevelItemCount() == 1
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
    assert names(window.project) == [("note", "Note 1")]


def test_discard_prompt_blocks_new_project(window, monkeypatch):
    window.new_item("book")
    monkeypatch.setattr(window, "confirm_discard", lambda: False)
    window.new_project()
    assert names(window.project) == [("book", "Book 1")]
    monkeypatch.setattr(window, "confirm_discard", lambda: True)
    window.new_project()
    assert names(window.project) == []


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
    assert [n.name for n in window.project.root.children] == ["Book 1"]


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
    window.new_item("graph")
    assert not shown(window, book_btn) and shown(window, graph_btn) and shown(window, always_btn)
    window.open_item(book)
    assert shown(window, book_btn) and not shown(window, graph_btn)
    window.close_item(book)
    window.close_item(window.project.root.children[1])
    assert not shown(window, book_btn) and not shown(window, graph_btn) and shown(window, always_btn)
    with pytest.raises(ValueError):
        window.add_to_toolbar("test.always", "folder")


def test_properties_follow_current_editor(window):
    props_a, props_b = QLabel("a"), QLabel("b")
    window.register_editor("book", lambda item, win: _KindLabel("book", props_a))
    window.register_editor("graph", lambda item, win: _KindLabel("graph", props_b))
    window.register_editor("note", lambda item, win: _KindLabel("note"))
    book = window.new_item("book")
    window.new_item("graph")
    assert window._properties.widget is props_b
    window.open_item(book)
    assert window._properties.widget is props_a
    window.new_item("note")
    assert window._properties.widget is None
    # Closing a tab hands the panel to the tab that becomes current, and an editor that is not current cannot change it.
    window.close_item(window.project.root.children[2])
    assert window._properties.widget is props_b
    window.open_item(book)
    other = window._open[window.project.root.children[1].id]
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
    assert window.project.root.children == [] and window._tree.topLevelItemCount() == 0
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
    assert window.project.root.children == [first, second]


def test_new_item_undo_removes_item_and_tab(window):
    window.register_editor("graph", lambda item, win: QLabel("g"))
    node = window.new_item("graph")
    assert window._tabs.count() == 1
    window.undo_stack.undo()
    assert node not in window.project.root.children and window._tabs.count() == 0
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
    window.close_item(window.project.root.children[1])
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

def test_overview_button_is_a_toggle_after_the_file_buttons(window):
    action = window.commands.action("view.overview")
    assert action.isCheckable() and not action.isChecked()
    assert not action.isEnabled()
    assert not window.set_overview(True) and not window.overview_active
    buttons = [window._toolbar.widgetForAction(a) for a in window._toolbar.actions()]
    commands = [b.command.id for b in buttons if isinstance(b, CommandButton)]
    assert commands[:4] == ["file.new", "file.open", "file.save", "view.overview"]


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
    window.new_item("book")
    book = window.open_item(window.project.root.children[0])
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
    window.new_project()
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


def test_badge_icon_draws_the_whole_base_icon_right_of_the_number():
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QPainter, QPixmap
    from xyplane.ui import mainwindow as mw
    base = theme.icon("Graph")
    ratio = 2
    shifted = mw.BADGE_PX + mw.BADGE_GAP_PX
    badged = mw._badge_icon(base, (3, False)).pixmap(QSize(shifted + 16, 16), ratio).toImage()
    ref = QPixmap(16 * ratio, 16 * ratio)
    ref.setDevicePixelRatio(ratio)
    ref.fill(Qt.transparent)
    p = QPainter(ref)
    base.paint(p, QRect(0, 0, 16, 16))
    p.end()
    ref = ref.toImage()
    assert badged.width() == (shifted + 16) * ratio
    # The icon area holds the whole icon: every pixel equals the original icon drawn at 16 x 16, and the
    # bottom-right quadrant is not empty.
    left = shifted * ratio
    same = all(badged.pixelColor(left + x, y) == ref.pixelColor(x, y)
               for x in range(ref.width()) for y in range(ref.height()))
    assert same
    half = ref.width() // 2
    assert any(ref.pixelColor(x, y).alpha() > 0 for x in range(half, ref.width()) for y in range(half, ref.height()))


def test_tree_badges_put_a_number_left_of_the_icon(window):
    graph = window.new_item("graph")
    book = window.new_item("book")
    base = window._tree.iconSize().width()
    window.set_tree_badges({graph.id: (2, True)})
    wide = window._tree.iconSize().width()
    assert wide > base == 16
    item = window._tree_items[graph.id]
    assert item.icon(0).actualSize(window._tree.iconSize()).width() == wide
    assert window._tree_items[book.id].icon(0).actualSize(window._tree.iconSize()).width() == wide
    window.refresh_tree()
    assert window._tree_items[graph.id].icon(0).actualSize(window._tree.iconSize()).width() == wide
    window.set_tree_badges(None)
    assert window._tree.iconSize().width() == 16
