import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane import xypfile
from xyplane.model import Book, Folder, Graph, Project, keep_items_in_folders
from xyplane.ui.mainwindow import MainWindow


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


def names(folder):
    return [c.name for c in folder.children]


def test_old_starter_level_is_taken_out_and_loose_items_go_into_a_folder():
    old = keep_items_in_folders(Project(Folder("Project", [Folder("Project1", [Folder("Folder 1", [Book("B")])])])))
    assert names(old.root) == ["Folder 1"] and names(old.root.children[0]) == ["B"]

    book, graph = Book("B"), Graph("G")
    a, b = Folder("A"), Folder("B dir", [Folder("Folder 1")])
    mixed = keep_items_in_folders(Project(Folder("Project", [a, book, b, graph])))
    assert names(mixed.root) == ["A", "Folder 2", "B dir"]
    assert mixed.root.children[1].children == [book, graph]

    # A top folder with items in it is the user's own group and stays.
    kept = keep_items_in_folders(Project(Folder("Project", [Folder("Raw data", [Book("B")])])))
    assert names(kept.root) == ["Raw data"]


def test_the_top_row_is_the_project_named_after_its_file(window, tmp_path):
    tree = window._tree
    assert tree.topLevelItemCount() == 1
    top = tree.topLevelItem(0)
    assert top.data(0, Qt.UserRole) is window.project.root and top.text(0) == "Untitled"
    assert not top.flags() & Qt.ItemIsDragEnabled
    assert window.save_project(tmp_path / "work.xyp")
    assert top.text(0) == "work"

    tree.setCurrentItem(top)
    for cid in ("tree.rename", "tree.duplicate", "tree.delete"):
        assert not window.commands.action(cid).isEnabled()
    assert not window.delete_selected_items() and not window.rename_selected_item()
    QTest.mouseDClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier, tree.visualItemRect(top).center())
    assert tree.state() != tree.State.EditingState and top.text(0) == "work"


def test_new_items_under_the_project_go_into_a_folder_in_one_undo_step(window):
    root, stack = window.project.root, window.undo_stack
    book = window.new_item("book")
    folder, = root.children
    assert isinstance(folder, Folder) and folder.name == "Folder 1" and folder.children == [book]
    assert stack.count() == 1
    stack.undo()
    assert root.children == []
    stack.redo()
    assert names(root) == ["Folder 1"]

    window._tree.setCurrentItem(window._tree.topLevelItem(0))
    assert window.target_folder() is root
    graph = window.new_item("graph")
    assert names(root) == ["Folder 1"] and root.children[0].children[-1] is graph
    window._tree.setCurrentItem(window._tree.topLevelItem(0))
    other = window.new_item("folder")
    assert names(root) == ["Folder 1", other.name]


def test_opening_a_file_puts_loose_items_into_a_folder(window, tmp_path):
    path = tmp_path / "loose.xyp"
    book = Book("Loose")
    xypfile.save(Project(Folder("Project", [book])), path)
    assert window.open_project(path)
    folder, = window.project.root.children
    assert folder.name == "Folder 1" and names(folder) == ["Loose"]
    top = window._tree.topLevelItem(0)
    assert top.text(0) == "loose" and top.child(0).child(0).text(0) == "Loose"


def test_folder_arrow_keeps_its_gap_and_toggles_beside_the_badges(window):
    graph = Graph("G")
    folder = Folder("Run", [graph])
    window._set_project(Project(Folder("Project", [folder])), None)
    tree = window._tree
    item = window._tree_items[folder.id]
    for badges in (None, {graph.id: (1, True)}):
        window.set_tree_badges(badges)
        QApplication.processEvents()
        glyph_left = tree.icon_rect(item).right() + 1 - 16
        assert glyph_left - tree.arrow_right(item) == tree.BRANCH_GAP
        y = tree.visualItemRect(item).center().y()
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=QPoint(tree.arrow_right(item) - 4, y))
        assert not item.isExpanded()
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=QPoint(tree.arrow_right(item) - 4, y))
        assert item.isExpanded()
