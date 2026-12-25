"""The item models and selection model of the item widgets, tested without a view."""
from PySide6 import _itemwidgets as iw
from PySide6._core import QItemSelectionModel, QModelIndex, QObject


class _Host(QObject):
    def __init__(self):
        super().__init__()
        self._hidden_items = set()
        self._model = iw._TreeModel(self)

    def _forget_item(self, item):
        pass

    def _items_changed(self):
        pass

    def mimeTypes(self):
        return []


def _tree():
    iw.QTreeWidget = _Host
    host = _Host()
    a = iw.QTreeWidgetItem(["a"])
    b = iw.QTreeWidgetItem(a, ["b"])
    c = iw.QTreeWidgetItem(["c"])
    host._model._root.addChild(a)
    host._model._root.addChild(c)
    return host._model, a, b, c


def test_hierarchy_and_data_changes():
    model, a, b, c = _tree()
    log = []
    model.dataChanged.connect(lambda tl, br, roles: log.append((tl.row(), tl.column())))
    assert model.rowCount() == 2 and model.rowCount(model.index(0, 0)) == 1
    assert model.index(0, 0).child(0, 0).parent().data() == "a"
    b.setText(0, "bb")
    b.setText(0, "bb")
    assert log == [(0, 0)]


def test_selection_signals_and_removal():
    model, a, b, c = _tree()
    sm = iw._ItemSelectionModel(model)
    seen = []
    sm.currentChanged.connect(lambda cur, prev: seen.append(cur.data()))
    child = model.index(0, 0).child(0, 0)
    sm.setCurrentIndex(child, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
    assert sm.isSelected(child) and seen == ["b"]
    sm.select(model.index(1, 0), QItemSelectionModel.Toggle | QItemSelectionModel.Rows)
    assert [i.data() for i in sm.selectedIndexes()] == ["b", "c"]
    a.removeChild(b)
    assert [i.data() for i in sm.selectedIndexes()] == ["c"]
    assert not sm.currentIndex().isValid() or sm.currentIndex().data() != "b"


def test_list_items_and_table_model():
    item = iw.QTableWidgetItem("x")
    assert int(item.flags()) & int(iw.Qt.ItemIsEditable)
    table = iw._TableModel(2, 2, type("V", (), {"itemPrototype": lambda s: None})())
    assert table.rowCount() == 2 and table.headerData(1, iw.Qt.Horizontal, 0) == 2
    assert table.insert_rows(1, 1) and table.rowCount() == 3
    assert not table.index(5, 0).isValid()
