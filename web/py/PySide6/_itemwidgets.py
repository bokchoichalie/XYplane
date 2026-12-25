"""The item widgets: QListWidget, QTreeWidget and QTableWidget with their items, over the item models they keep.

The item classes hold the data of one row or cell and tell the model about each change. The models implement
the QAbstractItemModel interface over the items, so the views read them as they read any model. A model index of
a list or tree keeps its item as the internal pointer, which is also what the selection model keys on.
"""

import bisect
import fnmatch
import re

from ._base import Qt, QEnum, QtBase
from ._core import (QAbstractItemModel, QEvent, QItemSelection, QItemSelectionModel, QItemSelectionRange, QMimeData,
                    QModelIndex, QObject, QPersistentModelIndex, QTimer, Signal)
from ._geom import QPoint, QRect, QSize
from ._gui import QDrag, QIcon, QPalette
from ._paint import QBrush, QFont, QPainter, QRegion
from ._style import QStyle, QStyleOption, QStyleOptionViewItem
from ._views import QAbstractItemView, QHeaderView, QStyledItemDelegate, QTableView, _empty_model

__all__ = ["QListView", "QListWidget", "QListWidgetItem", "QTreeView", "QTreeWidget", "QTreeWidgetItem",
           "QTableWidget", "QTableWidgetItem", "QTableWidgetSelectionRange"]

_DISPLAY = int(Qt.DisplayRole)
_DECORATION = int(Qt.DecorationRole)
_EDIT = int(Qt.EditRole)
_TOOLTIP = int(Qt.ToolTipRole)
_STATUSTIP = int(Qt.StatusTipRole)
_WHATSTHIS = int(Qt.WhatsThisRole)
_FONT = int(Qt.FontRole)
_ALIGNMENT = int(Qt.TextAlignmentRole)
_BACKGROUND = int(Qt.BackgroundRole)
_FOREGROUND = int(Qt.ForegroundRole)
_CHECKSTATE = int(Qt.CheckStateRole)
_SIZEHINT = int(Qt.SizeHintRole)

_SELECTABLE = int(Qt.ItemIsSelectable)
_ENABLED = int(Qt.ItemIsEnabled)
_CHECKABLE = int(Qt.ItemIsUserCheckable)
_DRAGGABLE = int(Qt.ItemIsDragEnabled)
_DROPPABLE = int(Qt.ItemIsDropEnabled)
_EDITABLE = int(Qt.ItemIsEditable)

_MISSING = object()


def _flags(value):
    return QEnum(int(value), "", "ItemFlag")


_LIST_FLAGS = _flags(_SELECTABLE | _CHECKABLE | _ENABLED | _DRAGGABLE)
_TREE_FLAGS = _flags(_SELECTABLE | _CHECKABLE | _ENABLED | _DRAGGABLE | _DROPPABLE)
_TABLE_FLAGS = _flags(_SELECTABLE | _CHECKABLE | _ENABLED | _DRAGGABLE | _DROPPABLE | _EDITABLE)


def _norm(role):
    role = int(role)
    return _DISPLAY if role == _EDIT else role


def _same(a, b):
    """Whether two stored values are the same value, as QVariant compares them."""
    if a is b:
        return True
    if isinstance(a, QIcon) and isinstance(b, QIcon):
        return a.cacheKey() == b.cacheKey()
    try:
        return bool(a == b)
    except Exception:
        return False


def _text_of(value):
    if isinstance(value, str):
        return value
    return "" if value is None else str(value)


def _brush_of(value):
    return value if isinstance(value, QBrush) else QBrush(value)


def _check_state(value):
    return Qt.Unchecked if value is None else Qt.CheckState(int(value))


def _roles_of(role):
    return (_DISPLAY, _EDIT) if role == _DISPLAY else (role,)


def _sort_key(item, column):
    value = item.data(column, _DISPLAY) if isinstance(item, QTreeWidgetItem) else item.data(_DISPLAY)
    if isinstance(value, str):
        return (1, value.casefold(), value)
    if value is None:
        return (0, 0, "")
    try:
        return (0, float(value), "")
    except (TypeError, ValueError):
        return (1, str(value).casefold(), str(value))


class _Roles:
    """The role accessors the three item classes share, over `self._get(role)` and `self._put(role, value)`."""

    def text(self):
        return _text_of(self._get(_DISPLAY))

    def setText(self, text):
        self._put(_DISPLAY, text)

    def icon(self):
        icon = self._get(_DECORATION)
        return icon if isinstance(icon, QIcon) else QIcon()

    def setIcon(self, icon):
        self._put(_DECORATION, icon)

    def toolTip(self):
        return _text_of(self._get(_TOOLTIP))

    def setToolTip(self, text):
        self._put(_TOOLTIP, text)

    def statusTip(self):
        return _text_of(self._get(_STATUSTIP))

    def setStatusTip(self, text):
        self._put(_STATUSTIP, text)

    def whatsThis(self):
        return _text_of(self._get(_WHATSTHIS))

    def setWhatsThis(self, text):
        self._put(_WHATSTHIS, text)

    def font(self):
        font = self._get(_FONT)
        return QFont(font) if isinstance(font, QFont) else QFont()

    def setFont(self, font):
        self._put(_FONT, font)

    def textAlignment(self):
        value = self._get(_ALIGNMENT)
        return 0 if value is None else value

    def setTextAlignment(self, alignment):
        self._put(_ALIGNMENT, alignment)

    def background(self):
        value = self._get(_BACKGROUND)
        return value if isinstance(value, QBrush) else QBrush()

    def setBackground(self, brush):
        self._put(_BACKGROUND, _brush_of(brush))

    def foreground(self):
        value = self._get(_FOREGROUND)
        return value if isinstance(value, QBrush) else QBrush()

    def setForeground(self, brush):
        self._put(_FOREGROUND, _brush_of(brush))

    def checkState(self):
        return _check_state(self._get(_CHECKSTATE))

    def setCheckState(self, state):
        self._put(_CHECKSTATE, Qt.CheckState(int(state)))

    def sizeHint(self):
        value = self._get(_SIZEHINT)
        return QSize(value) if isinstance(value, QSize) else QSize()

    def setSizeHint(self, size):
        self._put(_SIZEHINT, size)


class _FlatItem(_Roles, QtBase):
    """An item of a list or a table: one value per role."""


    def _init_item(self, type_, flags):
        self._values = {}
        self._flags = flags
        self._type = type_
        self._view = None
        self._deleted = False

    def _get(self, role):
        return self._values.get(role)

    def _put(self, role, value):
        self.setData(role, value)

    def type(self):
        return self._type

    def data(self, role):
        return self._values.get(_norm(role))

    def setData(self, role, value):
        role = _norm(role)
        old = self._values.get(role, _MISSING)
        if old is not _MISSING and _same(old, value):
            return
        self._values[role] = value
        if self._view is not None:
            self._view._model.item_changed(self, _roles_of(role))

    def flags(self):
        return self._flags

    def setFlags(self, flags):
        self._flags = _flags(flags)
        if self._view is not None:
            self._view._model.item_changed(self, ())

    def _copy_from(self, other):
        self._values = dict(other._values)
        self._flags = other._flags
        self._type = other._type

    def __lt__(self, other):
        return self.text() < other.text()

    def __repr__(self):
        return f"{type(self).__name__}({self.text()!r})"


# Lists

class QListWidgetItem(_FlatItem):
    def __init__(self, *args, type=0):
        self._init_item(type, _LIST_FLAGS)
        view = None
        rest = list(args)
        if rest and isinstance(rest[0], QListWidgetItem):
            self._copy_from(rest[0])
            return
        if rest and isinstance(rest[0], QIcon):
            self._values[_DECORATION] = rest.pop(0)
        if rest and isinstance(rest[0], str):
            self._values[_DISPLAY] = rest.pop(0)
        if rest and isinstance(rest[0], QListWidget):
            view = rest.pop(0)
        if rest and isinstance(rest[0], int):
            self._type = rest.pop(0)
        if view is not None:
            view.addItem(self)

    def clone(self):
        return QListWidgetItem(self)

    def listWidget(self):
        return self._view

    def isHidden(self):
        return self._view is not None and self._view.isRowHidden(self._view.row(self))

    def setHidden(self, hide):
        if self._view is not None:
            self._view.setRowHidden(self._view.row(self), hide)

    def isSelected(self):
        view = self._view
        return view is not None and view.selectionModel().isSelected(view._model.index_of(self))

    def setSelected(self, select):
        view = self._view
        if view is None:
            return
        mode = view.selectionMode()
        if mode == QListWidget.NoSelection:
            return
        if mode == QListWidget.SingleSelection:
            view.selectionModel().clearSelection()
        command = QItemSelectionModel.Select if select else QItemSelectionModel.Deselect
        view.selectionModel().select(view._model.index_of(self), command)


class _ListModel(QAbstractItemModel):
    def __init__(self, view):
        super().__init__(view)
        self._view = view
        self._items = []
        self._cached = None

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._items)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else 1

    def index(self, row, column=0, parent=None):
        if (parent is not None and parent.isValid()) or column != 0 or not 0 <= row < len(self._items):
            return QModelIndex()
        return QModelIndex(row, 0, self, self._items[row])

    def parent(self, index=None):
        return QModelIndex() if isinstance(index, QModelIndex) else QObject.parent(self)

    def hasIndex(self, row, column, parent=None):
        return (parent is None or not parent.isValid()) and column == 0 and 0 <= row < len(self._items)

    def index_of(self, item, column=0):
        if item is None or item._view is not self._view:
            return QModelIndex()
        return QModelIndex(self._items.index(item), column, self, item)

    def _index_for(self, pointer, column):
        return self.index_of(pointer, column)

    def pointers_in(self, parent, first, last):
        return self._items[first:last + 1]

    def at(self, row):
        return self._items[row] if 0 <= row < len(self._items) else None

    def data(self, index, role=0):
        if index.isValid() and index.model() is self and index.row() < len(self._items):
            return self._items[index.row()].data(role)
        return None

    def setData(self, index, value, role=2):
        if not index.isValid() or index.row() >= len(self._items):
            return False
        self._items[index.row()].setData(role, value)
        return True

    def flags(self, index):
        if not index.isValid() or index.row() >= len(self._items) or index.model() is not self:
            return _flags(_DROPPABLE)
        return self._items[index.row()].flags()

    def headerData(self, section, orientation, role=0):
        return None

    def item_changed(self, item, roles=()):
        if item._view is not self._view:
            return
        index = self.index_of(item)
        self.dataChanged.emit(index, index, list(roles))

    def insert(self, row, item):
        if item is None or item._view is not None:
            return
        row = max(0, min(row, len(self._items)))
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.insert(row, item)
        item._view = self._view
        self.endInsertRows()

    def take(self, row):
        if not 0 <= row < len(self._items):
            return None
        self.beginRemoveRows(QModelIndex(), row, row)
        item = self._items.pop(row)
        item._view = None
        self.endRemoveRows()
        return item

    def clear(self):
        self.beginResetModel()
        for item in self._items:
            item._view = None
            item._deleted = True
        self._items = []
        self.endResetModel()

    def sort(self, column, order=0):
        self.layoutAboutToBeChanged.emit()
        self._items.sort(key=lambda i: _sort_key(i, 0), reverse=int(order) == int(Qt.DescendingOrder))
        self.layoutChanged.emit()

    def mimeTypes(self):
        return self._view.mimeTypes()

    def mimeData(self, indexes):
        items = [self._items[i.row()] for i in indexes if i.isValid()]
        return self._view.mimeData(items)

    def supportedDropActions(self):
        return self._view.supportedDropActions()

    def dropMimeData(self, data, action, row, column, parent):
        return False


# Trees

class QTreeWidgetItem(_Roles, QtBase):
    def __init__(self, *args, type=0):
        self._cols = []
        self._flags = _TREE_FLAGS
        self._type = type
        self._view = None
        self._par = None
        self._children = []
        self._is_root = False
        self._disabled = False
        self._expanded = False
        self._spanning = False
        self._hidden = False
        self._policy = 2
        self._deleted = False
        rest = list(args)
        parent = preceding = strings = None
        if rest and isinstance(rest[0], (QTreeWidget, QTreeWidgetItem)):
            parent = rest.pop(0)
        if rest and isinstance(rest[0], QTreeWidgetItem):
            preceding = rest.pop(0)
        if rest and isinstance(rest[0], (list, tuple)):
            strings = rest.pop(0)
        if rest and isinstance(rest[0], int):
            self._type = rest.pop(0)
        if strings is not None:
            for column, text in enumerate(strings):
                self.setText(column, text)
        if isinstance(parent, QTreeWidget):
            parent = parent._model._root
        if parent is not None:
            at = len(parent._children)
            if preceding is not None and preceding._par is parent:
                at = parent._children.index(preceding) + 1
            parent.insertChild(at, self)

    # Data

    def _column(self, column):
        if column < 0:
            return None
        while len(self._cols) <= column:
            self._cols.append({})
        return self._cols[column]

    def _get_column(self, column, role):
        if 0 <= column < len(self._cols):
            return self._cols[column].get(role)
        return None

    # The shared role accessors act on column 0 through these two.
    def _get(self, role):
        return self._get_column(0, role)

    def _put(self, role, value):
        self.setData(0, role, value)

    def text(self, column=0):
        return _text_of(self._get_column(column, _DISPLAY))

    def setText(self, column, text):
        self.setData(column, _DISPLAY, text)

    def icon(self, column=0):
        icon = self._get_column(column, _DECORATION)
        return icon if isinstance(icon, QIcon) else QIcon()

    def setIcon(self, column, icon):
        self.setData(column, _DECORATION, icon)

    def toolTip(self, column=0):
        return _text_of(self._get_column(column, _TOOLTIP))

    def setToolTip(self, column, text):
        self.setData(column, _TOOLTIP, text)

    def statusTip(self, column=0):
        return _text_of(self._get_column(column, _STATUSTIP))

    def setStatusTip(self, column, text):
        self.setData(column, _STATUSTIP, text)

    def whatsThis(self, column=0):
        return _text_of(self._get_column(column, _WHATSTHIS))

    def setWhatsThis(self, column, text):
        self.setData(column, _WHATSTHIS, text)

    def font(self, column=0):
        font = self._get_column(column, _FONT)
        return QFont(font) if isinstance(font, QFont) else QFont()

    def setFont(self, column, font):
        self.setData(column, _FONT, font)

    def textAlignment(self, column=0):
        value = self._get_column(column, _ALIGNMENT)
        return 0 if value is None else value

    def setTextAlignment(self, column, alignment):
        self.setData(column, _ALIGNMENT, alignment)

    def background(self, column=0):
        value = self._get_column(column, _BACKGROUND)
        return value if isinstance(value, QBrush) else QBrush()

    def setBackground(self, column, brush):
        self.setData(column, _BACKGROUND, _brush_of(brush))

    def foreground(self, column=0):
        value = self._get_column(column, _FOREGROUND)
        return value if isinstance(value, QBrush) else QBrush()

    def setForeground(self, column, brush):
        self.setData(column, _FOREGROUND, _brush_of(brush))

    def checkState(self, column=0):
        return _check_state(self._get_column(column, _CHECKSTATE))

    def setCheckState(self, column, state):
        self.setData(column, _CHECKSTATE, Qt.CheckState(int(state)))

    def sizeHint(self, column=0):
        value = self._get_column(column, _SIZEHINT)
        return QSize(value) if isinstance(value, QSize) else QSize()

    def setSizeHint(self, column, size):
        self.setData(column, _SIZEHINT, size)

    def data(self, column, role):
        return self._get_column(column, _norm(role))

    def setData(self, column, role, value):
        if column < 0:
            return
        role = _norm(role)
        cell = self._column(column)
        old = cell.get(role, _MISSING)
        if old is not _MISSING and _same(old, value):
            return
        cell[role] = value
        if role == _CHECKSTATE and self._flags & int(Qt.ItemIsAutoTristate):
            for child in self._children:
                if child._get_column(column, role) is not None:
                    child.setData(column, role, value)
        self._notify(column, _roles_of(role))

    def _notify(self, column, roles):
        model = self._model()
        if model is not None:
            model.emit_data_changed(self, column, roles)

    def emitDataChanged(self):
        self._notify(-1, ())

    def _model(self):
        return self._view._model if self._view is not None else None

    def columnCount(self):
        return len(self._cols)

    def type(self):
        return self._type

    def flags(self):
        return self._flags

    def setFlags(self, flags):
        flags = int(flags)
        enable = bool(flags & _ENABLED)
        changed_state = bool(int(self._flags) & _ENABLED) != enable
        changed_explicit = self._disabled == enable
        self._disabled = not enable
        parent = self.parent()
        if enable and parent is not None and not int(parent._flags) & _ENABLED:
            self._flags = _flags(flags & ~_ENABLED)
        else:
            self._flags = _flags(flags)
        if changed_state and changed_explicit:
            self._propagate_disabled()
        self._notify(-1, ())

    def _propagate_disabled(self):
        enable = bool(int(self._flags) & _ENABLED)
        stack = list(self._children)
        while stack:
            item = stack.pop()
            if not item._disabled:
                old = int(item._flags)
                item._flags = _flags(old | _ENABLED if enable else old & ~_ENABLED)
                if int(item._flags) != old:
                    item._notify(-1, ())
            stack.extend(item._children)

    def isDisabled(self):
        return not int(self._flags) & _ENABLED

    def setDisabled(self, disabled):
        flags = int(self._flags)
        self.setFlags(flags & ~_ENABLED if disabled else flags | _ENABLED)

    def isHidden(self):
        view = self._view
        if view is None or self._is_root:
            return False
        return self in view._hidden_items

    def setHidden(self, hide):
        view = self._view
        if view is None or self._is_root:
            return
        parent = self._par
        view.setRowHidden(parent._children.index(self), view._model._index_of(parent), hide)

    def isSelected(self):
        view = self._view
        if view is None or self._is_root:
            return False
        return view.selectionModel().isSelected(view._model._index_of(self, 0))

    def setSelected(self, select):
        view = self._view
        if view is None or self._is_root:
            return
        mode = view.selectionMode()
        if mode == QTreeWidget.NoSelection:
            return
        if mode == QTreeWidget.SingleSelection:
            view.selectionModel().clearSelection()
        command = QItemSelectionModel.Select if select else QItemSelectionModel.Deselect
        if view.selectionBehavior() == QTreeWidget.SelectRows:
            command = command | QItemSelectionModel.Rows
        view.selectionModel().select(view._model._index_of(self, 0), command)

    def isExpanded(self):
        return self._view is not None and self._expanded and not self._is_root

    def setExpanded(self, expand):
        view = self._view
        if view is not None and not self._is_root:
            view.setExpanded(view._model._index_of(self, 0), expand)

    def isFirstColumnSpanned(self):
        return self._view is not None and self._spanning

    def setFirstColumnSpanned(self, span):
        view = self._view
        if view is not None and not self._is_root:
            parent = self._par
            view.setFirstColumnSpanned(parent._children.index(self), view._model._index_of(parent), span)

    def childIndicatorPolicy(self):
        return self._policy

    def setChildIndicatorPolicy(self, policy):
        if self._policy != int(policy):
            self._policy = int(policy)
            model = self._model()
            if model is not None:
                view = self._view
                view._items_changed()

    def treeWidget(self):
        return self._view

    def parent(self):
        par = self._par
        return None if par is None or par._is_root else par

    def child(self, index):
        return self._children[index] if 0 <= index < len(self._children) else None

    def childCount(self):
        return len(self._children)

    def indexOfChild(self, child):
        for row, item in enumerate(self._children):
            if item is child:
                return row
        return -1

    def addChild(self, child):
        if child is not None:
            self.insertChild(len(self._children), child)

    def addChildren(self, children):
        self.insertChildren(len(self._children), children)

    def insertChild(self, index, child):
        if (index < 0 or index > len(self._children) or child is None or child._view is not None
                or child._par is not None):
            return
        model = self._model()
        if model is not None:
            model.begin_insert_items(self, index, 1)
            stack = [child]
            while stack:
                item = stack.pop()
                item._view = self._view
                stack.extend(item._children)
        child._par = self
        self._children.insert(index, child)
        if not int(self._flags) & _ENABLED and not child._disabled:
            child._flags = _flags(int(child._flags) & ~_ENABLED)
            child._propagate_disabled()
        if model is not None:
            model.end_insert_items()

    def insertChildren(self, index, children):
        if index < 0 or index > len(self._children):
            return
        children = [c for c in children if c is not None and c._view is None and c._par is None]
        if not children:
            return
        model = self._model()
        if model is not None:
            model.begin_insert_items(self, index, len(children))
        for offset, child in enumerate(children):
            child._par = self
            self._children.insert(index + offset, child)
            if model is not None:
                stack = [child]
                while stack:
                    item = stack.pop()
                    item._view = self._view
                    stack.extend(item._children)
        if model is not None:
            model.end_insert_items()

    def removeChild(self, child):
        if child is None:
            return
        index = self.indexOfChild(child)
        if index >= 0:
            self.takeChild(index)

    def takeChild(self, index):
        if not 0 <= index < len(self._children):
            return None
        model = self._model()
        if model is not None:
            model.begin_remove_items(self, index, 1)
        item = self._children.pop(index)
        _detach(item)
        if model is not None:
            model.end_remove_items()
        return item

    def takeChildren(self):
        if not self._children:
            return []
        model = self._model()
        if model is not None:
            model.begin_remove_items(self, 0, len(self._children))
        removed, self._children = self._children, []
        for item in removed:
            _detach(item)
        if model is not None:
            model.end_remove_items()
        return removed

    def sortChildren(self, column, order, recursive=True):
        model = self._model()
        if model is not None:
            model.layoutAboutToBeChanged.emit()
        self._sort(column, order, recursive)
        if model is not None:
            model.layoutChanged.emit()

    def _sort(self, column, order, recursive):
        self._children.sort(key=lambda i: _sort_key(i, column), reverse=int(order) == int(Qt.DescendingOrder))
        if recursive:
            for child in self._children:
                child._sort(column, order, True)

    def clone(self):
        item = QTreeWidgetItem(type=self._type)
        item._cols = [dict(c) for c in self._cols]
        item._flags = self._flags
        item._disabled = self._disabled
        for child in self._children:
            item.addChild(child.clone())
        return item

    def __lt__(self, other):
        column = self._view.sortColumn() if self._view is not None else 0
        return _sort_key(self, column) < _sort_key(other, column)

    def __repr__(self):
        return f"QTreeWidgetItem({self.text(0)!r})"


def _detach(item):
    """Take a removed item and its subtree out of the view: the view keeps no state of them."""
    stack = [item]
    while stack:
        current = stack.pop()
        view = current._view
        if view is not None:
            view._forget_item(current)
        current._view = None
        current._expanded = False
        current._spanning = False
        stack.extend(current._children)
    item._par = None


def _delete_subtree(item):
    stack = [item]
    while stack:
        current = stack.pop()
        current._deleted = True
        stack.extend(current._children)


class _TreeModel(QAbstractItemModel):
    def __init__(self, view):
        super().__init__(view)
        self._view = view
        self._root = QTreeWidgetItem()
        self._root._is_root = True
        self._root._view = view
        self._header = QTreeWidgetItem()
        self._header._view = view
        self._ncols = 0
        self._cached = None
        self.set_column_count(1)

    # Structure

    def set_column_count(self, columns):
        if columns < 0 or columns == self._ncols:
            return
        if columns < self._ncols:
            self.beginRemoveColumns(QModelIndex(), columns, self._ncols - 1)
            del self._header._cols[columns:]
            self._ncols = columns
            self.endRemoveColumns()
        else:
            first = self._ncols
            self.beginInsertColumns(QModelIndex(), first, columns - 1)
            for column in range(first, columns):
                self._header._column(column)[_DISPLAY] = str(column + 1)
            self._ncols = columns
            self.endInsertColumns()

    def rowCount(self, parent=None):
        if parent is None or not parent.isValid():
            return len(self._root._children)
        item = parent.internalPointer()
        return len(item._children) if item is not None else 0

    def columnCount(self, parent=None):
        return self._ncols

    def hasChildren(self, parent=None):
        if parent is None or not parent.isValid():
            return bool(self._root._children)
        item = parent.internalPointer()
        if item is None:
            return False
        policy = item._policy
        if policy == 0:
            return True
        if policy == 1:
            return False
        return bool(item._children)

    def index(self, row, column=0, parent=None):
        if row < 0 or column < 0 or column >= self._ncols:
            return QModelIndex()
        owner = self._root if parent is None or not parent.isValid() else parent.internalPointer()
        if owner is None or row >= len(owner._children):
            return QModelIndex()
        return QModelIndex(row, column, self, owner._children[row])

    def hasIndex(self, row, column, parent=None):
        return self.index(row, column, parent).isValid()

    def parent(self, index=None):
        if not isinstance(index, QModelIndex):
            return QObject.parent(self)
        item = index.internalPointer()
        if item is None or not index.isValid():
            return QModelIndex()
        par = item._par
        if par is None or par._is_root:
            return QModelIndex()
        return self._index_of(par, 0)

    def _index_of(self, item, column=0):
        if item is None or item._is_root or item._view is not self._view or item._par is None:
            return QModelIndex()
        row = item._par.indexOfChild(item)
        return QModelIndex(row, column, self, item)

    def index_of(self, item, column=0):
        return self._index_of(item, column)

    def _index_for(self, pointer, column):
        if column >= self._ncols:
            return QModelIndex()
        return self._index_of(pointer, column)

    def pointers_in(self, parent, first, last):
        owner = self._root if not parent.isValid() else parent.internalPointer()
        out = []
        stack = list(owner._children[first:last + 1])
        while stack:
            item = stack.pop()
            out.append(item)
            stack.extend(item._children)
        return out

    def item(self, index):
        return index.internalPointer() if index.isValid() and index.model() is self else None

    def data(self, index, role=0):
        item = self.item(index)
        return item.data(index.column(), role) if item is not None else None

    def setData(self, index, value, role=2):
        item = self.item(index)
        if item is None:
            return False
        item.setData(index.column(), role, value)
        return True

    def flags(self, index):
        if not index.isValid():
            return _flags(_DROPPABLE)
        item = self.item(index)
        return item.flags() if item is not None else _flags(_DROPPABLE)

    def headerData(self, section, orientation, role=0):
        if orientation == Qt.Vertical:
            return None
        if section < 0 or section >= self._ncols:
            return None
        return self._header.data(section, role)

    def setHeaderData(self, section, orientation, value, role=2):
        if orientation == Qt.Vertical or section < 0 or section >= self._ncols:
            return False
        self._header.setData(section, role, value)
        return True

    # Changes the items report

    def emit_data_changed(self, item, column, roles):
        if item is self._header:
            if column < 0:
                self.headerDataChanged.emit(Qt.Horizontal, 0, max(self._ncols - 1, 0))
            else:
                self.headerDataChanged.emit(Qt.Horizontal, column, column)
            return
        if item._is_root or self.signalsBlocked():
            return
        if column < 0:
            top_left = self._index_of(item, 0)
            bottom_right = QModelIndex(top_left.row(), max(self._ncols - 1, 0), self, item)
        else:
            if column >= self._ncols:
                return
            top_left = bottom_right = self._index_of(item, column)
        if top_left.isValid():
            self.dataChanged.emit(top_left, bottom_right, list(roles))

    def begin_insert_items(self, parent_item, row, count):
        self.beginInsertRows(self._index_of(parent_item), row, row + count - 1)

    def end_insert_items(self):
        self.endInsertRows()

    def begin_remove_items(self, parent_item, row, count):
        self.beginRemoveRows(self._index_of(parent_item), row, row + count - 1)

    def end_remove_items(self):
        self.endRemoveRows()

    def clear(self):
        self.beginResetModel()
        for item in self._root._children:
            _detach(item)
            _delete_subtree(item)
        self._root._children = []
        self.endResetModel()

    def sort(self, column, order=0):
        self._root.sortChildren(column, order, True)

    def mimeTypes(self):
        return self._view.mimeTypes()

    def mimeData(self, indexes):
        items = [self.item(i) for i in indexes if i.isValid() and i.column() == 0]
        self._cached = indexes
        try:
            return self._view.mimeData(items)
        finally:
            self._cached = None

    def supportedDropActions(self):
        return self._view.supportedDropActions()

    def dropMimeData(self, data, action, row, column, parent):
        return False


# Tables

class QTableWidgetItem(_FlatItem):
    def __init__(self, *args, type=0):
        self._init_item(type, _TABLE_FLAGS)
        self._values_set = False
        rest = list(args)
        if rest and isinstance(rest[0], QTableWidgetItem):
            self._copy_from(rest[0])
            return
        icon = None
        if rest and isinstance(rest[0], QIcon):
            icon = rest.pop(0)
        if rest and isinstance(rest[0], str):
            self._values[_DISPLAY] = rest.pop(0)
        if icon is not None:
            self._values[_DECORATION] = icon
        if rest and isinstance(rest[0], int):
            self._type = rest.pop(0)

    def clone(self):
        return QTableWidgetItem(self)

    def tableWidget(self):
        return self._view

    def row(self):
        return self._view._model.position_of(self)[0] if self._view is not None else -1

    def column(self):
        return self._view._model.position_of(self)[1] if self._view is not None else -1

    def isSelected(self):
        view = self._view
        if view is None:
            return False
        row, column = view._model.position_of(self)
        return view.selectionModel().isSelected(view._model.index(row, column))

    def setSelected(self, select):
        view = self._view
        if view is None:
            return
        row, column = view._model.position_of(self)
        command = QItemSelectionModel.Select if select else QItemSelectionModel.Deselect
        view.selectionModel().select(view._model.index(row, column), command)


class QTableWidgetSelectionRange:
    def __init__(self, *args):
        if len(args) == 4:
            self._top, self._left, self._bottom, self._right = args
        elif len(args) == 1:
            other = args[0]
            self._top, self._left, self._bottom, self._right = (
                other._top, other._left, other._bottom, other._right)
        else:
            self._top, self._left, self._bottom, self._right = -1, -1, -2, -2

    def topRow(self):
        return self._top

    def bottomRow(self):
        return self._bottom

    def leftColumn(self):
        return self._left

    def rightColumn(self):
        return self._right

    def rowCount(self):
        return self._bottom - self._top + 1

    def columnCount(self):
        return self._right - self._left + 1

    def __eq__(self, other):
        return (isinstance(other, QTableWidgetSelectionRange)
                and (self._top, self._left, self._bottom, self._right)
                == (other._top, other._left, other._bottom, other._right))

    def __hash__(self):
        return hash((self._top, self._left, self._bottom, self._right))


class _TableModel(QAbstractItemModel):
    def __init__(self, rows, columns, view):
        super().__init__(view)
        self._view = view
        self._rows = [[None] * columns for _ in range(rows)]
        self._ncols = columns
        self._vheader = [None] * rows
        self._hheader = [None] * columns

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else self._ncols

    def index(self, row, column=0, parent=None):
        if (parent is not None and parent.isValid()) or not (0 <= row < len(self._rows) and 0 <= column < self._ncols):
            return QModelIndex()
        return QModelIndex(row, column, self)

    def hasIndex(self, row, column, parent=None):
        return self.index(row, column, parent).isValid()

    def parent(self, index=None):
        return QModelIndex() if isinstance(index, QModelIndex) else QObject.parent(self)

    def item(self, row, column):
        if 0 <= row < len(self._rows) and 0 <= column < self._ncols:
            return self._rows[row][column]
        return None

    def position_of(self, item):
        for row, cells in enumerate(self._rows):
            for column, cell in enumerate(cells):
                if cell is item:
                    return row, column
        return -1, -1

    def data(self, index, role=0):
        item = self.item(index.row(), index.column()) if index.isValid() else None
        return item.data(role) if item is not None else None

    def setData(self, index, value, role=2):
        if not index.isValid():
            return False
        item = self.item(index.row(), index.column())
        if item is not None:
            item.setData(role, value)
            return True
        if value is None:
            return False
        item = self._view.itemPrototype().clone() if self._view.itemPrototype() is not None else QTableWidgetItem()
        item._view = self._view
        item.setData(role, value)
        self._rows[index.row()][index.column()] = item
        self.dataChanged.emit(index, index, list(_roles_of(_norm(role))))
        return True

    def flags(self, index):
        if not index.isValid():
            return _flags(_DROPPABLE)
        item = self.item(index.row(), index.column())
        return item.flags() if item is not None else _TABLE_FLAGS

    def headerData(self, section, orientation, role=0):
        if section < 0:
            return None
        items = self._hheader if orientation == Qt.Horizontal else self._vheader
        item = items[section] if section < len(items) else None
        if item is not None:
            return item.data(role)
        if role == _DISPLAY:
            return section + 1
        return None

    def setHeaderData(self, section, orientation, value, role=2):
        items = self._hheader if orientation == Qt.Horizontal else self._vheader
        if section < 0 or section >= len(items):
            return False
        item = items[section]
        if item is None:
            item = QTableWidgetItem()
            item._view = self._view
            item._flags = _flags(_ENABLED)
            items[section] = item
        item.setData(role, value)
        return True

    def item_changed(self, item, roles=()):
        row, column = self.position_of(item)
        if row < 0:
            for items, orientation in ((self._hheader, Qt.Horizontal), (self._vheader, Qt.Vertical)):
                for section, header in enumerate(items):
                    if header is item:
                        self.headerDataChanged.emit(orientation, section, section)
                        return
            return
        index = self.index(row, column)
        self.dataChanged.emit(index, index, list(roles))

    def set_item(self, row, column, item):
        if not (0 <= row < len(self._rows) and 0 <= column < self._ncols):
            return
        old = self._rows[row][column]
        if old is item:
            return
        if item is not None:
            if item._view is not None:
                return
            item._view = self._view
        if old is not None:
            old._view = None
            old._deleted = True
        self._rows[row][column] = item
        index = self.index(row, column)
        self.dataChanged.emit(index, index, [])

    def take_item(self, row, column):
        item = self.item(row, column)
        if item is None:
            return None
        item._view = None
        self._rows[row][column] = None
        index = self.index(row, column)
        self.dataChanged.emit(index, index, [])
        return item

    def set_header_item(self, section, orientation, item):
        items = self._hheader if orientation == Qt.Horizontal else self._vheader
        if section < 0 or section >= len(items):
            return
        old = items[section]
        if old is item:
            return
        if item is not None:
            item._view = self._view
            item._flags = _flags(_ENABLED)
        if old is not None:
            old._view = None
            old._deleted = True
        items[section] = item
        self.headerDataChanged.emit(orientation, section, section)

    def insert_rows(self, row, count):
        if count < 1 or row < 0 or row > len(self._rows):
            return False
        self.beginInsertRows(QModelIndex(), row, row + count - 1)
        for _ in range(count):
            self._rows.insert(row, [None] * self._ncols)
            self._vheader.insert(row, None)
        self.endInsertRows()
        return True

    def remove_rows(self, row, count):
        if count < 1 or row < 0 or row + count > len(self._rows):
            return False
        self.beginRemoveRows(QModelIndex(), row, row + count - 1)
        for _ in range(count):
            for item in self._rows.pop(row):
                if item is not None:
                    item._view = None
                    item._deleted = True
            header = self._vheader.pop(row)
            if header is not None:
                header._view = None
                header._deleted = True
        self.endRemoveRows()
        return True

    def insert_columns(self, column, count):
        if count < 1 or column < 0 or column > self._ncols:
            return False
        self.beginInsertColumns(QModelIndex(), column, column + count - 1)
        for cells in self._rows:
            cells[column:column] = [None] * count
        self._hheader[column:column] = [None] * count
        self._ncols += count
        self.endInsertColumns()
        return True

    def remove_columns(self, column, count):
        if count < 1 or column < 0 or column + count > self._ncols:
            return False
        self.beginRemoveColumns(QModelIndex(), column, column + count - 1)
        for cells in self._rows:
            for item in cells[column:column + count]:
                if item is not None:
                    item._view = None
                    item._deleted = True
            del cells[column:column + count]
        for header in self._hheader[column:column + count]:
            if header is not None:
                header._view = None
                header._deleted = True
        del self._hheader[column:column + count]
        self._ncols -= count
        self.endRemoveColumns()
        return True

    def clear_contents(self):
        self.beginResetModel()
        for cells in self._rows:
            for column, item in enumerate(cells):
                if item is not None:
                    item._view = None
                    item._deleted = True
                    cells[column] = None
        self.endResetModel()

    def clear(self):
        for items in (self._vheader, self._hheader):
            for section, item in enumerate(items):
                if item is not None:
                    item._view = None
                    item._deleted = True
                    items[section] = None
        self.clear_contents()

    def mimeTypes(self):
        return self._view.mimeTypes()

    def supportedDropActions(self):
        return self._view.supportedDropActions()


# Selection

_CLEAR = int(QItemSelectionModel.Clear)
_SELECT = int(QItemSelectionModel.Select)
_DESELECT = int(QItemSelectionModel.Deselect)
_TOGGLE = int(QItemSelectionModel.Toggle)
_CURRENT = int(QItemSelectionModel.Current)
_ROWS = int(QItemSelectionModel.Rows)
_COLUMNS = int(QItemSelectionModel.Columns)


class _ItemRange(QItemSelectionRange):
    """A block of cells under one parent. Unlike the flat range of the core it knows that parent."""

    def __init__(self, model, parent, top, left, bottom, right):
        self._model = model
        self._parent = parent
        self._top, self._left, self._bottom, self._right = top, left, bottom, right

    def model(self):
        return self._model

    def parent(self):
        return self._parent

    def topLeft(self):
        return self._model.index(self._top, self._left, self._parent)

    def bottomRight(self):
        return self._model.index(self._bottom, self._right, self._parent)

    def contains(self, index, column=None, parent=None):
        if column is not None:
            row, col, par = index, column, parent if parent is not None else QModelIndex()
        else:
            row, col, par = index.row(), index.column(), index.parent()
        return (par == self._parent and self._top <= row <= self._bottom and self._left <= col <= self._right)

    def cells(self):
        return [self._model.index(r, c, self._parent) for r in range(self._top, self._bottom + 1)
                for c in range(self._left, self._right + 1)]

    def indexes(self):
        out = []
        for index in self.cells():
            flags = int(index.flags())
            if flags & _SELECTABLE and flags & _ENABLED:
                out.append(index)
        return out


class _ItemSelectionModel(QItemSelectionModel):
    """The selection model of the item widgets. It keeps cells by item, so rows may move, sort or come and go
    while the selection stays on the same items."""

    def __init__(self, model, parent=None):
        super().__init__(model, parent)
        self._cells = {}
        self._pending = {}
        self._pending_command = 0
        self._current_key = None
        model.rowsAboutToBeRemoved.connect(self._rows_about_to_be_removed)
        model.modelReset.connect(self.reset)

    def setModel(self, model):
        self._model = model

    # Keys

    @staticmethod
    def _key(index):
        return (index.internalPointer(), index.column())

    def _index(self, key):
        return self._model._index_for(key[0], key[1])

    def _effective(self):
        keys = dict(self._cells)
        if self._pending:
            command = self._pending_command
            if command & _DESELECT:
                for key in self._pending:
                    keys.pop(key, None)
            elif command & _TOGGLE:
                for key in self._pending:
                    if key in keys:
                        del keys[key]
                    else:
                        keys[key] = None
            elif command & _SELECT:
                keys.update(self._pending)
        return keys

    def _selection_of(self, keys):
        """A QItemSelection of the cells of `keys`, one range for each run of columns of a row."""
        found = {}
        for key in keys:
            index = self._index(key)
            if index.isValid():
                found.setdefault((id(index.internalPointer()) if index.internalPointer() is not None else 0,
                                  index.row(), id(index.parent().internalPointer())), []).append(index)
        out = QItemSelection()
        for indexes in found.values():
            indexes.sort(key=lambda i: i.column())
            start = previous = indexes[0].column()
            for index in indexes[1:]:
                if index.column() != previous + 1:
                    out.append(_ItemRange(self._model, indexes[0].parent(), indexes[0].row(), start,
                                          indexes[0].row(), previous))
                    start = index.column()
                previous = index.column()
            out.append(_ItemRange(self._model, indexes[0].parent(), indexes[0].row(), start, indexes[0].row(),
                                  previous))
        return out

    def _targets(self, target):
        if isinstance(target, QModelIndex):
            return [target] if target.isValid() else []
        out = []
        for part in target:
            if isinstance(part, _ItemRange):
                out.extend(c for c in part.cells() if c.isValid())
            else:
                for row in range(part.top(), part.bottom() + 1):
                    for column in range(part.left(), part.right() + 1):
                        index = self._model.index(row, column)
                        if index.isValid():
                            out.append(index)
        return out

    def _expand(self, indexes, command):
        out = {}
        model = self._model
        for index in indexes:
            parent = index.parent()
            if command & _ROWS:
                cells = [model.index(index.row(), c, parent) for c in range(model.columnCount(parent))]
            elif command & _COLUMNS:
                cells = [model.index(r, index.column(), parent) for r in range(model.rowCount(parent))]
            else:
                cells = [index]
            for cell in cells:
                if cell.isValid():
                    out[self._key(cell)] = None
        return out

    def _emit_change(self, old, new):
        selected = [k for k in new if k not in old]
        deselected = [k for k in old if k not in new]
        if selected or deselected:
            self.selectionChanged.emit(self._selection_of(selected), self._selection_of(deselected))

    # Selection

    def select(self, target, command=None):
        command = _SELECT if command is None else int(command)
        if command == 0:
            return
        old = self._effective()
        selection = self._expand(self._targets(target), command)
        if command & _CLEAR:
            self._cells = {}
            self._pending = {}
        if not command & _CURRENT:
            self._cells = self._effective()
            self._pending = {}
        if command & (_TOGGLE | _SELECT | _DESELECT):
            self._pending_command = command
            self._pending = selection
        self._emit_change(old, self._effective())

    def selection(self):
        return self._selection_of(self._effective())

    def hasSelection(self):
        return any(self._visible(k) for k in self._effective())

    def _visible(self, key):
        index = self._index(key)
        return index.isValid() and bool(int(index.flags()) & _SELECTABLE)

    def selectedIndexes(self):
        out = []
        for key in self._effective():
            index = self._index(key)
            if index.isValid():
                flags = int(index.flags())
                if flags & _SELECTABLE and flags & _ENABLED:
                    out.append(index)
        return out

    def isSelected(self, index):
        if not index.isValid() or index.model() is not self._model:
            return False
        if not int(index.flags()) & _SELECTABLE:
            return False
        key = self._key(index)
        if key in self._cells:
            selected = True
        else:
            selected = False
        if self._pending:
            command = self._pending_command
            if command & _DESELECT and selected:
                selected = key not in self._pending
            elif command & _TOGGLE:
                selected ^= key in self._pending
            elif command & _SELECT:
                selected = selected or key in self._pending
        return selected

    def _row_selected(self, row, parent):
        model = self._model
        columns = model.columnCount(parent)
        return columns > 0 and all(self.isSelected(model.index(row, c, parent)) for c in range(columns))

    def isRowSelected(self, row, parent=None):
        return self._row_selected(row, parent if parent is not None else QModelIndex())

    def isColumnSelected(self, column, parent=None):
        parent = parent if parent is not None else QModelIndex()
        rows = self._model.rowCount(parent)
        return rows > 0 and all(self.isSelected(self._model.index(r, column, parent)) for r in range(rows))

    def selectedRows(self, column=0):
        out, seen = [], set()
        for key in self._effective():
            index = self._index(key)
            if not index.isValid():
                continue
            parent = index.parent()
            mark = (id(index.internalPointer()), )
            if mark in seen:
                continue
            seen.add(mark)
            if self._row_selected(index.row(), parent):
                out.append(self._model.index(index.row(), column, parent))
        return out

    def selectedColumns(self, row=0):
        out, seen = [], set()
        for key in self._effective():
            index = self._index(key)
            if index.isValid() and index.column() not in seen:
                seen.add(index.column())
                if self.isColumnSelected(index.column(), index.parent()):
                    out.append(self._model.index(row, index.column(), index.parent()))
        return out

    def clearSelection(self):
        if not self._cells and not self._pending:
            return
        self.select(QItemSelection(), QItemSelectionModel.Clear)

    # Current

    def currentIndex(self):
        if self._current_key is None:
            return QModelIndex()
        return self._index(self._current_key)

    def setCurrentIndex(self, index, command=None):
        command = 0 if command is None else int(command)
        key = self._key(index) if index.isValid() else None
        if key == self._current_key:
            if command:
                self.select(index, command)
            return
        previous = self.currentIndex()
        self._current_key = key
        if command:
            self.select(index, command)
        self._emit_current(index, previous)

    def _emit_current(self, current, previous):
        self.currentChanged.emit(current, previous)
        if current.row() != previous.row() or current.parent() != previous.parent():
            self.currentRowChanged.emit(current, previous)
        if current.column() != previous.column() or current.parent() != previous.parent():
            self.currentColumnChanged.emit(current, previous)

    def clearCurrentIndex(self):
        if self._current_key is not None:
            previous = self.currentIndex()
            self._current_key = None
            self._emit_current(QModelIndex(), previous)

    def clear(self):
        self.clearSelection()
        self.clearCurrentIndex()

    def reset(self, *args):
        self._cells = {}
        self._pending = {}
        self._current_key = None

    def _rows_about_to_be_removed(self, parent, first, last):
        model = self._model
        gone = {id(p) for p in model.pointers_in(parent, first, last)}
        if not gone:
            return
        key = self._current_key
        if key is not None and id(key[0]) in gone:
            old = self.currentIndex()
            if old.isValid() and old.parent() == parent and first <= old.row() <= last:
                if first > 0:
                    new = model.index(first - 1, old.column(), parent)
                elif last < model.rowCount(parent) - 1:
                    new = model.index(last + 1, old.column(), parent)
                else:
                    new = QModelIndex()
                self._current_key = self._key(new) if new.isValid() else None
                self._emit_current(new, old)
            else:
                self._current_key = None
        removed = [k for k in self._effective() if id(k[0]) in gone]
        if removed:
            deselected = self._selection_of(removed)
            self._cells = {k: v for k, v in self._cells.items() if id(k[0]) not in gone}
            self._pending = {k: v for k, v in self._pending.items() if id(k[0]) not in gone}
            self.selectionChanged.emit(QItemSelection(), deselected)


_MODEL_MIME = "application/x-qabstractitemmodeldatalist"


def _text_matches(value, text, flags):
    """Whether `value` matches `text` as QAbstractItemModel.match with `flags` would find it."""
    flags = int(flags)
    kind = flags & 0xF
    sensitive = bool(flags & int(Qt.MatchCaseSensitive))
    if kind == int(Qt.MatchExactly):
        return value == text
    if kind == int(Qt.MatchFixedString):
        return value == text if sensitive else value.lower() == text.lower()
    a, b = (value, text) if sensitive else (value.lower(), text.lower())
    if kind == int(Qt.MatchContains):
        return b in a
    if kind == int(Qt.MatchStartsWith):
        return a.startswith(b)
    if kind == int(Qt.MatchEndsWith):
        return a.endswith(b)
    if kind == int(Qt.MatchWildcard):
        return fnmatch.fnmatchcase(a, b)
    return re.search(text, value, 0 if sensitive else re.IGNORECASE) is not None

# Views

def _hint_of(view, index, option):
    """The size an item asks for: its size hint role when the delegate is the plain styled one, else the delegate's
    own answer."""
    widget = view.indexWidget(index)
    if widget is not None:
        return widget.sizeHint()
    delegate = view.itemDelegate(index)
    if delegate is None:
        return QSize()
    if type(delegate).sizeHint is QStyledItemDelegate.sizeHint:
        value = index.data(_SIZEHINT)
        if isinstance(value, QSize) and value.isValid():
            return QSize(value)
    return delegate.sizeHint(option, index)


def _state_enum(value):
    return QEnum(value, "", "StateFlag")


class _ViewMixin:
    """What the list and tree views share: keeping one item current when rows go, the drag of the selection and
    the accept rules of a drop."""

    def _q_fix_current(self, parent, start, end):
        """Qt's single selection keeps one row current: when the current row goes, the neighbour takes over."""
        selection = self._q_selection
        if selection is None or self._q_selection_mode != int(QAbstractItemView.SingleSelection):
            return
        current = self.currentIndex()
        if not (current.isValid() and current.parent() == parent and start <= current.row() <= end):
            return
        model = self._q_model
        count = model.rowCount(parent)
        target = QModelIndex()
        if count <= end - start + 1:
            target = parent
        else:
            for row in range(start - 1, -1, -1) if start > 0 else range(end + 1, count):
                candidate = model.index(row, current.column(), parent)
                if self._q_is_enabled(candidate) and not self.isIndexHidden(candidate):
                    target = candidate
                    break
        selection.setCurrentIndex(target, self.selectionCommand(target, None) if target.isValid()
                                  else QItemSelectionModel.Clear)

    def startDrag(self, supported_actions=None):
        model = self._q_model
        indexes = [i for i in self.selectedIndexes() if int(model.flags(i)) & _DRAGGABLE]
        if not indexes:
            return
        data = model.mimeData(indexes)
        if data is None:
            return
        drag = QDrag(self)
        drag.setMimeData(data)
        actions = self.supportedDropActions() if hasattr(self, "supportedDropActions") else Qt.CopyAction
        drag.exec(actions, self._q_default_drop)

    def _q_can_drop(self, event):
        mode = self._q_drag_drop_mode
        if mode in (int(QAbstractItemView.NoDragDrop), int(QAbstractItemView.DragOnly)):
            return False
        if mode == int(QAbstractItemView.InternalMove) and event.source() is not self:
            return False
        data = event.mimeData()
        if data is None:
            return False
        return any(data.hasFormat(name) for name in self._q_model.mimeTypes())

    def dragEnterEvent(self, event):
        if self._q_can_drop(event):
            event.accept()
            self.setState(QAbstractItemView.DraggingState)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._q_can_drop(event):
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()

    def dropEvent(self, event):
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()


class QListView(_ViewMixin, QAbstractItemView):
    indexesMoved = Signal(object)

    _q_l_valid = False
    _q_l_pending = False
    _q_l_guard = False
    _q_column = 0
    _q_l_view_mode = 0
    _q_l_flow = 1
    _q_l_wrap = False
    _q_l_resize_mode = 0
    _q_l_movement = 0
    _q_l_layout_mode = 0
    _q_l_spacing = 0
    _q_l_uniform = False
    _q_l_batch = 100
    _q_l_word_wrap = False
    _q_l_rubber = False

    def __init__(self, parent=None):
        self._q_l_hidden = set()
        self._q_l_hints = {}
        self._q_l_rows = []
        self._q_l_rects = {}
        self._q_l_flow_pos = []
        self._q_l_contents = QSize(0, 0)
        self._q_l_grid = QSize()
        super().__init__(parent)
        self._q_l_view_mode = int(QListView.ListMode)
        self._q_l_flow = int(QListView.TopToBottom)
        self._q_l_resize_mode = int(QListView.Fixed)
        self._q_l_movement = int(QListView.Static)
        self._q_l_layout_mode = int(QListView.SinglePass)
        self._q_selection_mode = int(QAbstractItemView.SingleSelection)

    # Properties

    def setViewMode(self, mode):
        mode = int(mode)
        if mode == self._q_l_view_mode:
            return
        self._q_l_view_mode = mode
        if mode == int(QListView.IconMode):
            self._q_l_wrap = True
            self._q_l_flow = int(QListView.LeftToRight)
            self._q_l_movement = int(QListView.Free)
            self._q_l_spacing = 0
            self._q_l_uniform = False
        else:
            self._q_l_wrap = False
            self._q_l_flow = int(QListView.TopToBottom)
            self._q_l_movement = int(QListView.Static)
        self.doItemsLayout()

    def viewMode(self):
        return QListView.ViewMode(self._q_l_view_mode)

    def setFlow(self, flow):
        if int(flow) != self._q_l_flow:
            self._q_l_flow = int(flow)
            self.doItemsLayout()

    def flow(self):
        return QListView.Flow(self._q_l_flow)

    def setWrapping(self, enable):
        if bool(enable) != self._q_l_wrap:
            self._q_l_wrap = bool(enable)
            self.doItemsLayout()

    def isWrapping(self):
        return self._q_l_wrap

    def setResizeMode(self, mode):
        self._q_l_resize_mode = int(mode)

    def resizeMode(self):
        return QListView.ResizeMode(self._q_l_resize_mode)

    def setMovement(self, movement):
        self._q_l_movement = int(movement)

    def movement(self):
        return QListView.Movement(self._q_l_movement)

    def setLayoutMode(self, mode):
        self._q_l_layout_mode = int(mode)

    def layoutMode(self):
        return QListView.LayoutMode(self._q_l_layout_mode)

    def setSpacing(self, spacing):
        if spacing != self._q_l_spacing:
            self._q_l_spacing = int(spacing)
            self.doItemsLayout()

    def spacing(self):
        return self._q_l_spacing

    def setUniformItemSizes(self, enable):
        if bool(enable) != self._q_l_uniform:
            self._q_l_uniform = bool(enable)
            self.doItemsLayout()

    def uniformItemSizes(self):
        return self._q_l_uniform

    def setGridSize(self, size):
        self._q_l_grid = QSize(size)
        self.doItemsLayout()

    def gridSize(self):
        return QSize(self._q_l_grid)

    def setBatchSize(self, size):
        self._q_l_batch = int(size)

    def batchSize(self):
        return self._q_l_batch

    def setModelColumn(self, column):
        if column != self._q_column:
            self._q_column = int(column)
            self.doItemsLayout()

    def modelColumn(self):
        return self._q_column

    def setWordWrap(self, enable):
        self._q_l_word_wrap = bool(enable)

    def wordWrap(self):
        return self._q_l_word_wrap

    def setSelectionRectVisible(self, show):
        self._q_l_rubber = bool(show)

    def isSelectionRectVisible(self):
        return self._q_l_rubber

    def isRowHidden(self, row):
        return row in self._q_l_hidden

    def setRowHidden(self, row, hide):
        if hide:
            self._q_l_hidden.add(row)
        else:
            self._q_l_hidden.discard(row)
        self.doItemsLayout()

    def viewOptions(self):
        option = super().viewOptions()
        if self._q_l_view_mode == int(QListView.IconMode):
            option.decorationPosition = QStyleOptionViewItem.Top
            option.displayAlignment = Qt.AlignCenter
            option.decorationAlignment = Qt.AlignHCenter
        return option

    # Model changes

    def reset(self):
        self._q_l_hidden.clear()
        self._q_l_hints.clear()
        self._q_l_valid = False
        super().reset()

    def doItemsLayout(self):
        self._q_l_valid = False
        self._q_l_hints.clear()
        super().doItemsLayout()

    def scheduleDelayedItemsLayout(self):
        self._q_l_valid = False
        if not self._q_l_pending:
            self._q_l_pending = True
            QTimer.singleShot(0, self, self._q_l_run_pending)

    def _q_l_run_pending(self):
        self._q_l_pending = False
        self.doItemsLayout()

    def executeDelayedItemsLayout(self):
        if self._q_l_pending:
            self._q_l_pending = False
            self.doItemsLayout()

    def dataChanged(self, top_left, bottom_right, roles=None):
        first = top_left.row() if top_left.isValid() else 0
        last = bottom_right.row() if bottom_right.isValid() else first
        for row in range(first, last + 1):
            self._q_l_hints.pop(row, None)
        self._q_l_valid = False
        self.scheduleDelayedItemsLayout()
        self.viewport().update()

    def rowsInserted(self, parent, start, end):
        count = end - start + 1
        self._q_l_hidden = {row + count if row >= start else row for row in self._q_l_hidden}
        self._q_l_hints.clear()
        self.scheduleDelayedItemsLayout()
        self.viewport().update()

    def rowsAboutToBeRemoved(self, parent, start, end):
        self._q_fix_current(parent, start, end)
        super().rowsAboutToBeRemoved(parent, start, end)
        self._q_l_hints.clear()
        self._q_l_valid = False

    def _q_rows_removed_done(self, parent, first, last):
        count = last - first + 1
        self._q_l_hidden = {row - count if row > last else row for row in self._q_l_hidden
                            if not first <= row <= last}
        self._q_l_hints.clear()
        self.scheduleDelayedItemsLayout()
        self.viewport().update()

    def _q_layout_changed(self):
        self._q_l_hints.clear()
        super()._q_layout_changed()

    def event(self, event):
        if event.type() in (QEvent.StyleChange, QEvent.FontChange):
            self._q_l_hints.clear()
            self._q_l_valid = False
        return super().event(event)

    def resizeEvent(self, event):
        self._q_l_valid = False
        super().resizeEvent(event)

    def setIconSize(self, size):
        self._q_l_hints.clear()
        super().setIconSize(size)

    # Layout

    def _q_l_hint(self, row, option):
        hint = self._q_l_hints.get(row)
        if hint is None:
            index = self._q_model.index(row, self._q_column, self.rootIndex())
            hint = self._q_l_hints[row] = _hint_of(self, index, option)
        return hint

    def _q_l_ensure(self):
        if self._q_l_valid:
            return
        self._q_l_valid = True
        model, root = self._q_model, self.rootIndex()
        spacing = self._q_l_spacing
        viewport = self.viewport().size()
        option = self.viewOptions()
        grid = self._q_l_grid
        vertical = self._q_l_flow == int(QListView.TopToBottom)
        wrap = self._q_l_wrap
        rows, sizes = [], []
        first = None
        for row in range(model.rowCount(root)):
            if self.isRowHidden(row):
                continue
            size = self._q_l_hint(row, option)
            if self._q_l_uniform:
                if first is None:
                    first = size
                size = first
            if grid.isValid():
                size = QSize(grid)
            rows.append(row)
            sizes.append(size)
        rects = {}
        flow_pos = []
        position = spacing
        if not wrap:
            along = [(s.height() if vertical else s.width()) for s in sizes]
            cross_sizes = [(s.width() if vertical else s.height()) for s in sizes]
            cross = max(cross_sizes) if cross_sizes else 0
            room = (viewport.width() if vertical else viewport.height()) - 2 * spacing
            cross = cross if grid.isValid() else max(room, cross)
            for row, length in zip(rows, along):
                flow_pos.append(position - spacing)
                if vertical:
                    rects[row] = QRect(spacing, position, cross, length)
                else:
                    rects[row] = QRect(position, spacing, length, cross)
                position += length + 2 * spacing
            flow_pos.append(position - spacing)
            total = position - spacing if rows else 0
            contents = QSize(cross + 2 * spacing, total) if vertical else QSize(total, cross + 2 * spacing)
            if not rows:
                contents = QSize(0, 0)
        else:
            limit = viewport.height() if vertical else viewport.width()
            segment_start = spacing
            segment_cross = 0
            end = 0
            for row, size in zip(rows, sizes):
                length = size.height() if vertical else size.width()
                width = size.width() if vertical else size.height()
                if position > spacing and position + length + spacing > limit:
                    segment_start += segment_cross + 2 * spacing
                    position = spacing
                    segment_cross = 0
                if vertical:
                    rects[row] = QRect(segment_start, position, size.width(), size.height())
                else:
                    rects[row] = QRect(position, segment_start, size.width(), size.height())
                segment_cross = max(segment_cross, width)
                position += length + 2 * spacing
                end = max(end, position - spacing)
            far = segment_start + segment_cross + spacing
            contents = QSize(far, end) if vertical else QSize(end, far)
            if not rows:
                contents = QSize(0, 0)
        self._q_l_rows = rows
        self._q_l_rects = rects
        self._q_l_flow_pos = flow_pos
        self._q_l_contents = contents

    def _q_l_flow_axis(self, vertical_bar):
        """Whether a scroll bar runs along the flow of the items, where it can scroll them one by one."""
        vertical = self._q_l_flow == int(QListView.TopToBottom)
        return vertical_bar == vertical and not self._q_l_wrap

    def updateGeometries(self):
        if self._q_l_guard:
            return
        self._q_l_guard = True
        try:
            self._q_l_ensure()
            viewport = self.viewport().size()
            contents = self._q_l_contents
            rows = self._q_l_rows
            for bar, mode, vertical_bar, extent, total in (
                    (self.verticalScrollBar(), self._q_v_mode, True, viewport.height(), contents.height()),
                    (self.horizontalScrollBar(), self._q_h_mode, False, viewport.width(), contents.width())):
                if mode == int(QAbstractItemView.ScrollPerItem) and self._q_l_flow_axis(vertical_bar):
                    positions = self._q_l_flow_pos
                    if not positions or total <= extent:
                        pages = len(positions)
                    else:
                        last = positions[-1]
                        pages = sum(1 for p in positions if last - p <= extent) - 1
                    steps = len(rows)
                    bar.setRange(0, max(steps - pages, 0))
                    bar.setPageStep(pages)
                    bar.setSingleStep(1)
                else:
                    step = self._q_l_step_size(vertical_bar)
                    bar.setRange(0, max(total - extent, 0))
                    bar.setPageStep(extent)
                    bar.setSingleStep(step)
        finally:
            self._q_l_guard = False
        super().updateGeometries()

    def _q_l_step_size(self, vertical_bar):
        for row in self._q_l_rows[:1]:
            rect = self._q_l_rects[row]
            return (rect.height() if vertical_bar else rect.width()) + 2 * self._q_l_spacing
        return 1

    def _q_l_offset(self, bar, mode, vertical_bar):
        value = bar.value()
        if mode == int(QAbstractItemView.ScrollPerItem) and self._q_l_flow_axis(vertical_bar):
            positions = self._q_l_flow_pos
            if not positions:
                return 0
            return positions[min(value, len(positions) - 1)]
        return value

    def horizontalOffset(self):
        self._q_l_ensure()
        return self._q_l_offset(self.horizontalScrollBar(), self._q_h_mode, False)

    def verticalOffset(self):
        self._q_l_ensure()
        return self._q_l_offset(self.verticalScrollBar(), self._q_v_mode, True)

    def scrollContentsBy(self, dx, dy):
        self.viewport().update()
        self.updateEditorGeometries()

    def sizeHintForRow(self, row):
        model, root = self._q_model, self.rootIndex()
        if row < 0 or row >= model.rowCount(root):
            return -1
        return _hint_of(self, model.index(row, self._q_column, root), self.viewOptions()).height()

    def sizeHintForColumn(self, column):
        model, root = self._q_model, self.rootIndex()
        option = self.viewOptions()
        width = 0
        for row in range(model.rowCount(root)):
            if not self.isRowHidden(row):
                width = max(width, _hint_of(self, model.index(row, column, root), option).width())
        return width

    # Geometry of items

    def rectForIndex(self, index):
        self._q_l_ensure()
        if not self._q_is_index_valid(index) or index.column() != self._q_column:
            return QRect()
        rect = self._q_l_rects.get(index.row())
        return QRect(rect) if rect is not None else QRect()

    def visualRect(self, index):
        rect = self.rectForIndex(index)
        if rect.isNull():
            return QRect()
        return rect.translated(-self.horizontalOffset(), -self.verticalOffset())

    def isIndexHidden(self, index):
        return self.isRowHidden(index.row()) if index.isValid() else False

    def indexAt(self, point):
        self._q_l_ensure()
        x, y = point.x() + self.horizontalOffset(), point.y() + self.verticalOffset()
        rows = self._q_l_rows
        model, root = self._q_model, self.rootIndex()
        if not rows:
            return QModelIndex()
        candidates = rows
        if not self._q_l_wrap and self._q_l_flow == int(QListView.TopToBottom):
            at = bisect.bisect_right(self._q_l_flow_pos, y, 0, len(rows)) - 1
            candidates = rows[max(at, 0):at + 1]
        for row in candidates:
            rect = self._q_l_rects[row]
            if rect.contains(x, y):
                index = model.index(row, self._q_column, root)
                return index
        return QModelIndex()

    def scrollTo(self, index, hint=None):
        if hint is None:
            hint = QAbstractItemView.EnsureVisible
        hint = int(hint)
        self._q_l_ensure()
        if not self._q_is_index_valid(index) or index.row() not in self._q_l_rects:
            return
        viewport = self.viewport().size()
        rect = self.visualRect(index)
        for bar, mode, vertical_bar, extent in (
                (self.verticalScrollBar(), self._q_v_mode, True, viewport.height()),
                (self.horizontalScrollBar(), self._q_h_mode, False, viewport.width())):
            low = rect.top() if vertical_bar else rect.left()
            high = (rect.bottom() if vertical_bar else rect.right())
            size = (rect.height() if vertical_bar else rect.width())
            above = hint == int(QAbstractItemView.EnsureVisible) and (low < 0 or extent < size)
            below = hint == int(QAbstractItemView.EnsureVisible) and high > extent - 1 and extent >= size
            if mode == int(QAbstractItemView.ScrollPerItem) and self._q_l_flow_axis(vertical_bar):
                position = self._q_l_rows.index(index.row())
                positions = self._q_l_flow_pos
                value = bar.value()
                if hint == int(QAbstractItemView.PositionAtTop) or above:
                    value = position
                elif hint == int(QAbstractItemView.PositionAtBottom) or below:
                    end = positions[position] + size
                    value = position
                    while value > 0 and end - positions[value - 1] <= extent:
                        value -= 1
                elif hint == int(QAbstractItemView.PositionAtCenter):
                    end = positions[position] + size
                    value = position
                    while value > 0 and end - positions[value - 1] <= extent // 2 + size // 2:
                        value -= 1
                bar.setValue(value)
            else:
                value = bar.value()
                if hint == int(QAbstractItemView.PositionAtTop) or above:
                    value += low
                elif hint == int(QAbstractItemView.PositionAtBottom) or below:
                    value += min(low, high - extent + 1) if hint == int(QAbstractItemView.EnsureVisible) \
                        else high - extent + 1
                elif hint == int(QAbstractItemView.PositionAtCenter):
                    value += low - (extent - size) // 2
                bar.setValue(value)
        self.viewport().update()

    # Selection

    def setSelection(self, rect, command):
        self._q_l_ensure()
        rect = rect.normalized()
        dx, dy = self.horizontalOffset(), self.verticalOffset()
        area = rect.translated(dx, dy)
        model, root = self._q_model, self.rootIndex()
        selection = QItemSelection()
        for row in self._q_l_rows:
            if self._q_l_rects[row].intersects(area):
                index = model.index(row, self._q_column, root)
                selection.append(_ItemRange(model, root, row, self._q_column, row, self._q_column))
        self._q_selection.select(selection, command)

    def visualRegionForSelection(self, selection):
        rect = QRect()
        for index in selection.indexes():
            rect = rect.united(self.visualRect(index))
        return QRegion(rect) if rect.isValid() else QRegion()

    def moveCursor(self, action, modifiers):
        model, root = self._q_model, self.rootIndex()
        count = model.rowCount(root)
        if not count:
            return QModelIndex()
        self._q_l_ensure()
        current = self.currentIndex()
        vertical = self._q_l_flow == int(QListView.TopToBottom)

        def usable(row):
            index = model.index(row, self._q_column, root)
            return not self.isRowHidden(row) and bool(int(model.flags(index)) & _ENABLED)

        def step(start, delta):
            row = start + delta
            while 0 <= row < count and not usable(row):
                row += delta
            return row if 0 <= row < count else None

        row = current.row() if current.isValid() else -1
        move = QAbstractItemView
        target = None
        if action == move.MoveHome:
            target = step(-1, 1)
        elif action == move.MoveEnd:
            target = step(count, -1)
        elif action in (move.MovePageUp, move.MovePageDown):
            page = max(self.verticalScrollBar().pageStep() - 1 if vertical else
                       self.horizontalScrollBar().pageStep() - 1, 1)
            down = action == move.MovePageDown
            wanted = max(0, min(count - 1, (row if row >= 0 else 0) + (page if down else -page)))
            target = wanted if usable(wanted) else step(wanted, 1 if down else -1)
            if target is None:
                target = step(wanted, -1 if down else 1)
        elif action in (move.MoveDown, move.MoveRight, move.MoveNext):
            along = action == move.MoveDown if vertical else action == move.MoveRight
            if along or action == move.MoveNext:
                target = step(row, 1)
        elif action in (move.MoveUp, move.MoveLeft, move.MovePrevious):
            along = action == move.MoveUp if vertical else action == move.MoveLeft
            if along or action == move.MovePrevious:
                target = step(row, -1) if row >= 0 else None
        if target is None:
            return current
        return model.index(target, self._q_column, root)

    # Painting

    def _q_l_visible_rows(self, dirty, dx, dy):
        rows = self._q_l_rows
        area = dirty.translated(dx, dy)
        if not self._q_l_wrap and self._q_l_flow == int(QListView.TopToBottom) and self._q_l_flow_pos:
            positions = self._q_l_flow_pos
            first = max(bisect.bisect_right(positions, area.top(), 0, len(rows)) - 1, 0)
            out = []
            for row in rows[first:]:
                rect = self._q_l_rects[row]
                if rect.top() > area.bottom():
                    break
                if rect.intersects(area):
                    out.append(row)
            return out
        return [row for row in rows if self._q_l_rects[row].intersects(area)]

    def paintEvent(self, event):
        self._q_l_ensure()
        viewport = self.viewport()
        painter = QPainter(viewport)
        palette = self._q_view_palette()
        painter.fillRect(viewport.rect(), palette.brush(QPalette.Base))
        model, root = self._q_model, self.rootIndex()
        option = self.viewOptions()
        base_state = int(option.state)
        enabled = bool(base_state & int(QStyle.State_Enabled))
        selection = self._q_selection
        current = self.currentIndex()
        focused = self.hasFocus() or viewport.hasFocus()
        hover = self._q_hover._index
        dx, dy = self.horizontalOffset(), self.verticalOffset()
        alternate = self._q_alternating
        position = {row: n for n, row in enumerate(self._q_l_rows)} if alternate else None
        for row in self._q_l_visible_rows(event.rect(), dx, dy):
            index = model.index(row, self._q_column, root)
            opt = QStyleOptionViewItem(option)
            opt.rect = self._q_l_rects[row].translated(-dx, -dy)
            state = base_state
            if selection is not None and selection.isSelected(index):
                state |= int(QStyle.State_Selected)
            if index == hover:
                state |= int(QStyle.State_MouseOver)
            if enabled and not int(model.flags(index)) & _ENABLED:
                state &= ~int(QStyle.State_Enabled)
            if focused and index == current:
                state |= int(QStyle.State_HasFocus)
            opt.state = _state_enum(state)
            if alternate and position[row] & 1:
                opt.features = QEnum(int(opt.features) | int(QStyleOptionViewItem.Alternate), "", "ViewItemFeature")
            self.itemDelegate(index).paint(painter, opt, index)
        painter.end()


class QListWidget(QListView):
    currentItemChanged = Signal(object, object)
    currentTextChanged = Signal(str)
    currentRowChanged = Signal(int)
    itemPressed = Signal(object)
    itemClicked = Signal(object)
    itemDoubleClicked = Signal(object)
    itemActivated = Signal(object)
    itemEntered = Signal(object)
    itemChanged = Signal(object)
    itemSelectionChanged = Signal()

    _model = None
    _sorting = False
    _sort_order = Qt.AscendingOrder

    def __init__(self, parent=None):
        self._hidden_items = set()
        super().__init__(parent)
        model = _ListModel(self)
        self._model = model
        QListView.setModel(self, model)
        self.setSelectionModel(_ItemSelectionModel(model, self))
        self._q_selection_mode = int(QAbstractItemView.SingleSelection)
        self.clicked.connect(self._q_item_clicked)
        self.doubleClicked.connect(self._q_item_double_clicked)
        self.pressed.connect(self._q_item_pressed)
        self.activated.connect(self._q_item_activated)
        self.entered.connect(self._q_item_entered)
        model.dataChanged.connect(self._q_item_changed)

    def setModel(self, model):
        if self._model is None:
            QListView.setModel(self, model)

    def setSelectionModel(self, selection_model):
        old = self.selectionModel()
        if old is selection_model:
            return
        if isinstance(old, _ItemSelectionModel):
            old.selectionChanged.disconnect(self._q_selection_slot)
            old.currentChanged.disconnect(self._q_current_slot)
        super().setSelectionModel(selection_model)
        if isinstance(selection_model, _ItemSelectionModel):
            selection_model.selectionChanged.connect(self._q_selection_slot)
            selection_model.currentChanged.connect(self._q_current_slot)

    # Signals

    def _q_item_of(self, index):
        return index.internalPointer() if index.isValid() else None

    def _q_item_clicked(self, index):
        self.itemClicked.emit(self._q_item_of(index))

    def _q_item_double_clicked(self, index):
        self.itemDoubleClicked.emit(self._q_item_of(index))

    def _q_item_pressed(self, index):
        self.itemPressed.emit(self._q_item_of(index))

    def _q_item_activated(self, index):
        self.itemActivated.emit(self._q_item_of(index))

    def _q_item_entered(self, index):
        self.itemEntered.emit(self._q_item_of(index))

    def _q_item_changed(self, top_left, bottom_right, roles=None):
        if top_left.isValid() and top_left == bottom_right:
            self.itemChanged.emit(self._q_item_of(top_left))

    def _q_selection_slot(self, selected, deselected):
        self.itemSelectionChanged.emit()

    def _q_current_slot(self, current, previous):
        item = self._q_item_of(current)
        self.currentItemChanged.emit(item, self._q_item_of(previous))
        self.currentTextChanged.emit(item.text() if item is not None else "")
        self.currentRowChanged.emit(current.row() if current.isValid() else -1)

    # Hidden rows

    def isRowHidden(self, row):
        item = self._model.at(row) if self._model is not None else None
        return item is not None and item in self._hidden_items

    def setRowHidden(self, row, hide):
        item = self._model.at(row)
        if item is None:
            return
        if hide:
            self._hidden_items.add(item)
        else:
            self._hidden_items.discard(item)
        self.doItemsLayout()

    def isItemHidden(self, item):
        return item.isHidden()

    def setItemHidden(self, item, hide):
        item.setHidden(hide)

    # Items

    def count(self):
        return len(self._model._items)

    def item(self, row):
        return self._model.at(row)

    def row(self, item):
        if item is None or item._view is not self:
            return -1
        return self._model._items.index(item)

    def indexFromItem(self, item):
        return self._model.index_of(item)

    def itemFromIndex(self, index):
        if index.isValid() and index.model() is self._model:
            return index.internalPointer()
        return None

    def insertItem(self, row, item):
        if isinstance(item, str):
            item = QListWidgetItem(item)
        if item is None or item._view is not None:
            return
        if self._sorting:
            row = self._sorted_row(item)
        self._model.insert(row, item)

    def insertItems(self, row, labels):
        for offset, label in enumerate(labels):
            self.insertItem(row + offset, label)

    def addItem(self, item):
        self.insertItem(len(self._model._items), item)

    def addItems(self, labels):
        for label in labels:
            self.addItem(label)

    def takeItem(self, row):
        item = self._model.take(row)
        if item is not None:
            self._hidden_items.discard(item)
        return item

    def clear(self):
        self.selectionModel().clear()
        self._hidden_items.clear()
        self._model.clear()

    def _sorted_row(self, item):
        items = self._model._items
        key = _sort_key(item, 0)
        descending = int(self._sort_order) == int(Qt.DescendingOrder)
        low, high = 0, len(items)
        while low < high:
            middle = (low + high) // 2
            before = _sort_key(items[middle], 0) < key
            if descending:
                before = key < _sort_key(items[middle], 0)
            if before:
                low = middle + 1
            else:
                high = middle
        return low

    def sortItems(self, order=Qt.AscendingOrder):
        self._sort_order = order
        self._model.sort(0, order)

    def setSortingEnabled(self, enable):
        self._sorting = bool(enable)
        if enable:
            self.sortItems(self._sort_order)

    def isSortingEnabled(self):
        return self._sorting

    def findItems(self, text, flags):
        return [item for item in self._model._items if _text_matches(item.text(), text, flags)]

    def selectedItems(self):
        indexes = sorted(self.selectionModel().selectedIndexes(), key=lambda i: i.row())
        return [i.internalPointer() for i in indexes if not self.isRowHidden(i.row())]

    # Current

    def currentItem(self):
        return self._q_item_of(self.currentIndex())

    def setCurrentItem(self, item, command=None):
        index = self._model.index_of(item) if item is not None else QModelIndex()
        self.selectionModel().setCurrentIndex(index, self.selectionCommand(index) if command is None else command)

    def currentRow(self):
        index = self.currentIndex()
        return index.row() if index.isValid() else -1

    def setCurrentRow(self, row, command=None):
        index = self._model.index(row, 0)
        self.selectionModel().setCurrentIndex(index, self.selectionCommand(index) if command is None else command)

    # Geometry

    def itemAt(self, *args):
        point = args[0] if len(args) == 1 else QPoint(args[0], args[1])
        return self._q_item_of(self.indexAt(point))

    def visualItemRect(self, item):
        return self.visualRect(self._model.index_of(item))

    def scrollToItem(self, item, hint=QAbstractItemView.EnsureVisible):
        self.scrollTo(self._model.index_of(item), hint)

    # Editing and item widgets

    def editItem(self, item):
        self.edit(self._model.index_of(item))

    def openPersistentEditor(self, item):
        if isinstance(item, QModelIndex):
            return super().openPersistentEditor(item)
        super().openPersistentEditor(self._model.index_of(item))

    def closePersistentEditor(self, item):
        if isinstance(item, QModelIndex):
            return super().closePersistentEditor(item)
        super().closePersistentEditor(self._model.index_of(item))

    def isPersistentEditorOpen(self, item):
        if isinstance(item, QModelIndex):
            return super().isPersistentEditorOpen(item)
        return super().isPersistentEditorOpen(self._model.index_of(item))

    def setItemWidget(self, item, widget):
        self.setIndexWidget(self._model.index_of(item), widget)

    def itemWidget(self, item):
        return self.indexWidget(self._model.index_of(item))

    def removeItemWidget(self, item):
        self.setIndexWidget(self._model.index_of(item), None)

    # Drag and drop

    def mimeTypes(self):
        return [_MODEL_MIME]

    def mimeData(self, items):
        data = QMimeData()
        data.setData(_MODEL_MIME, b"")
        return data

    def supportedDropActions(self):
        return Qt.CopyAction | Qt.MoveAction

    def dropMimeData(self, index, data, action):
        return False


# Trees

class _TRow:
    __slots__ = ("index", "key", "level", "expanded", "children", "more", "spanning", "height", "y")

    def __init__(self, index, key, level):
        self.index = index
        self.key = key
        self.level = level
        self.expanded = False
        self.children = False
        self.more = False
        self.spanning = False
        self.height = 0
        self.y = 0


def _key_of(index):
    pointer = index.internalPointer()
    if pointer is not None:
        return pointer
    path = []
    while index.isValid():
        path.append(index.row())
        index = index.parent()
    return tuple(reversed(path))


class QTreeView(_ViewMixin, QAbstractItemView):
    expanded = Signal(object)
    collapsed = Signal(object)

    _q_t_valid = False
    _q_t_pending = False
    _q_t_guard = False
    _q_t_indent = 20
    _q_t_decorated = True
    _q_t_expandable = True
    _q_t_double_click = True
    _q_t_uniform = False
    _q_t_focus_all = False
    _q_t_animated = False
    _q_t_wrap = False
    _q_t_tree_pos = 0
    _q_t_sorting = False
    _q_t_sort_guard = False
    _q_t_header = None
    _q_t_delay = -1
    _q_t_skip_release = False
    _q_t_end = 0

    def __init__(self, parent=None):
        self._hidden_items = set()
        self._q_t_expanded = set()
        self._q_t_span = set()
        self._q_t_rows = []
        self._q_t_ys = []
        self._q_t_pos = {}
        self._q_t_heights = {}
        super().__init__(parent)
        self._q_selection_mode = int(QAbstractItemView.SingleSelection)
        self._q_behavior = int(QAbstractItemView.SelectRows)
        self._q_edit_triggers = int(QAbstractItemView.DoubleClicked) | int(QAbstractItemView.EditKeyPressed)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        header = QHeaderView(Qt.Horizontal, self)
        header.setSectionsMovable(True)
        header.setStretchLastSection(True)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._q_t_set_header(header)

    # Header

    def _q_t_set_header(self, header):
        old = self._q_t_header
        if old is not None:
            for signal, slot in self._q_t_header_slots(old):
                signal.disconnect(slot)
            old.hide()
            old.deleteLater()
        self._q_t_header = header
        if header.parent() is not self:
            header.setParent(self)
        header.setModel(self._q_model)
        for signal, slot in self._q_t_header_slots(header):
            signal.connect(slot)
        header.setFocusPolicy(Qt.NoFocus)
        header.setVisible(True)
        self.updateGeometries()

    def _q_t_header_slots(self, header):
        return ((header.sectionResized, self._q_t_section_resized), (header.sectionMoved, self._q_t_section_moved),
                (header.sectionCountChanged, self._q_t_section_count),
                (header.sectionHandleDoubleClicked, self.resizeColumnToContents),
                (header.geometriesChanged, self.updateGeometries),
                (header.sortIndicatorChanged, self._q_t_sort_indicator))

    def setHeader(self, header):
        if header is not None and header is not self._q_t_header:
            self._q_t_set_header(header)

    def header(self):
        return self._q_t_header

    def isHeaderHidden(self):
        return self._q_t_header.isHidden()

    def setHeaderHidden(self, hide):
        self._q_t_header.setHidden(bool(hide))
        self.updateGeometries()

    def _q_t_section_resized(self, column, old, new):
        self._q_t_schedule()

    def _q_t_section_moved(self, column, old, new):
        self.viewport().update()

    def _q_t_section_count(self, old, new):
        self._q_t_heights.clear()
        self._q_t_valid = False
        self._q_t_schedule()

    def _q_t_schedule(self):
        if not self._q_t_pending:
            self._q_t_pending = True
            QTimer.singleShot(0, self, self._q_t_run_pending)

    def _q_t_run_pending(self):
        self._q_t_pending = False
        self.updateGeometries()
        self.viewport().update()

    def setModel(self, model):
        if model is None:
            model = _empty_model()
        if model is self._q_model:
            return
        self._q_t_expanded.clear()
        self._q_t_span.clear()
        self._hidden_items.clear()
        self._q_t_valid = False
        header = self._q_t_header
        if header is not None:
            header.setModel(model)
        super().setModel(model)
        self.updateGeometries()

    def setRootIndex(self, index):
        self._q_t_valid = False
        super().setRootIndex(index)

    # Properties

    def indentation(self):
        return self._q_t_indent

    def setIndentation(self, indentation):
        if indentation != self._q_t_indent:
            self._q_t_indent = int(indentation)
            self.viewport().update()
            self.updateGeometries()

    def rootIsDecorated(self):
        return self._q_t_decorated

    def setRootIsDecorated(self, show):
        self._q_t_decorated = bool(show)
        self.viewport().update()

    def uniformRowHeights(self):
        return self._q_t_uniform

    def setUniformRowHeights(self, uniform):
        self._q_t_uniform = bool(uniform)
        self._q_t_valid = False

    def itemsExpandable(self):
        return self._q_t_expandable

    def setItemsExpandable(self, enable):
        self._q_t_expandable = bool(enable)

    def expandsOnDoubleClick(self):
        return self._q_t_double_click

    def setExpandsOnDoubleClick(self, enable):
        self._q_t_double_click = bool(enable)

    def allColumnsShowFocus(self):
        return self._q_t_focus_all

    def setAllColumnsShowFocus(self, enable):
        self._q_t_focus_all = bool(enable)
        self.viewport().update()

    def isAnimated(self):
        return self._q_t_animated

    def setAnimated(self, enable):
        self._q_t_animated = bool(enable)

    def wordWrap(self):
        return self._q_t_wrap

    def setWordWrap(self, enable):
        self._q_t_wrap = bool(enable)

    def autoExpandDelay(self):
        return self._q_t_delay

    def setAutoExpandDelay(self, delay):
        self._q_t_delay = int(delay)

    def treePosition(self):
        return self._q_t_tree_pos

    def setTreePosition(self, logical):
        self._q_t_tree_pos = int(logical)
        self.viewport().update()

    def isSortingEnabled(self):
        return self._q_t_sorting

    def setSortingEnabled(self, enable):
        enable = bool(enable)
        header = self._q_t_header
        self._q_t_sorting = enable
        header.setSortIndicatorShown(enable)
        header.setSectionsClickable(enable)
        if enable:
            self.sortByColumn(header.sortIndicatorSection(), header.sortIndicatorOrder())

    def sortByColumn(self, column, order=Qt.AscendingOrder):
        self._q_t_sort_guard = True
        try:
            self._q_t_header.setSortIndicator(column, order)
        finally:
            self._q_t_sort_guard = False
        self._q_model.sort(column, order)

    def _q_t_sort_indicator(self, column, order):
        if self._q_t_sorting and not self._q_t_sort_guard:
            self._q_model.sort(column, order)

    def columnViewportPosition(self, column):
        return self._q_t_header.sectionViewportPosition(column)

    def columnWidth(self, column):
        return self._q_t_header.sectionSize(column)

    def setColumnWidth(self, column, width):
        self._q_t_header.resizeSection(column, width)

    def columnAt(self, x):
        return self._q_t_header.logicalIndexAt(x)

    def isColumnHidden(self, column):
        return self._q_t_header.isSectionHidden(column)

    def setColumnHidden(self, column, hide):
        self._q_t_header.setSectionHidden(column, hide)

    def hideColumn(self, column):
        self.setColumnHidden(column, True)

    def showColumn(self, column):
        self.setColumnHidden(column, False)

    def resizeColumnToContents(self, column):
        self._q_t_ensure()
        header = self._q_t_header
        if column < 0 or column >= header.count():
            return
        header.resizeSection(column, max(self.sizeHintForColumn(column), header.sectionSizeHint(column)))

    # Rows: hidden, spanning, expanded

    def isRowHidden(self, row, parent=None):
        index = self._q_model.index(row, 0, parent if parent is not None else QModelIndex())
        return index.isValid() and _key_of(index) in self._hidden_items

    def setRowHidden(self, row, parent, hide):
        index = self._q_model.index(row, 0, parent if parent is not None else QModelIndex())
        if not index.isValid():
            return
        key = _key_of(index)
        if hide == (key in self._hidden_items):
            return
        if hide:
            self._hidden_items.add(key)
        else:
            self._hidden_items.discard(key)
        self._q_t_valid = False
        self.doItemsLayout()

    def isIndexHidden(self, index):
        return index.isValid() and _key_of(index) in self._hidden_items

    def isFirstColumnSpanned(self, row, parent=None):
        index = self._q_model.index(row, 0, parent if parent is not None else QModelIndex())
        return index.isValid() and _key_of(index) in self._q_t_span

    def setFirstColumnSpanned(self, row, parent, span):
        index = self._q_model.index(row, 0, parent if parent is not None else QModelIndex())
        if not index.isValid():
            return
        key = _key_of(index)
        if span:
            self._q_t_span.add(key)
        else:
            self._q_t_span.discard(key)
        self._q_t_valid = False
        self._q_t_after_span(index, bool(span))
        self.viewport().update()

    def _q_t_after_span(self, index, span):
        pass

    def _q_t_mark(self, index, expand):
        pass

    def _forget_item(self, item):
        self._hidden_items.discard(item)
        self._q_t_expanded.discard(item)
        self._q_t_span.discard(item)
        self._q_t_heights.pop(item, None)

    def _items_changed(self):
        self._q_t_valid = False
        self._q_t_heights.clear()
        self._q_t_schedule()
        self.viewport().update()

    def isExpanded(self, index):
        return index.isValid() and _key_of(index) in self._q_t_expanded

    def setExpanded(self, index, expand):
        if expand:
            self.expand(index)
        else:
            self.collapse(index)

    def expand(self, index):
        if not self._q_is_index_valid(index):
            return
        key = _key_of(index)
        if key in self._q_t_expanded:
            return
        self._q_t_expanded.add(key)
        self._q_t_mark(index, True)
        self._q_t_valid = False
        self.expanded.emit(index)
        self.updateGeometries()
        self.viewport().update()

    def collapse(self, index):
        if not self._q_is_index_valid(index):
            return
        key = _key_of(index)
        if key not in self._q_t_expanded:
            return
        self._q_t_expanded.discard(key)
        self._q_t_mark(index, False)
        self._q_t_valid = False
        self.collapsed.emit(index)
        self.updateGeometries()
        self.viewport().update()

    def _q_t_walk(self, parent=None):
        """The indexes under `parent` (the root for none), parents before their children."""
        model = self._q_model
        parent = self.rootIndex() if parent is None else parent
        stack = [(parent, 0)]
        while stack:
            owner, row = stack.pop()
            if row >= model.rowCount(owner):
                continue
            stack.append((owner, row + 1))
            index = model.index(row, 0, owner)
            yield index
            if model.hasChildren(index):
                stack.append((index, 0))

    def expandAll(self):
        for index in list(self._q_t_walk()):
            if _key_of(index) not in self._q_t_expanded:
                self._q_t_expanded.add(_key_of(index))
                self._q_t_mark(index, True)
                self.expanded.emit(index)
        self._q_t_valid = False
        self.updateGeometries()
        self.viewport().update()

    def collapseAll(self):
        for index in list(self._q_t_walk()):
            if _key_of(index) in self._q_t_expanded:
                self._q_t_expanded.discard(_key_of(index))
                self._q_t_mark(index, False)
                self.collapsed.emit(index)
        self._q_t_valid = False
        self.updateGeometries()
        self.viewport().update()

    def expandToDepth(self, depth):
        model = self._q_model
        for index in list(self._q_t_walk()):
            level = 0
            parent = index.parent()
            while parent.isValid():
                level += 1
                parent = parent.parent()
            if level < depth:
                if model.hasChildren(index):
                    self.expand(index)
            else:
                self.collapse(index)

    def expandRecursively(self, index, depth=-1):
        if not self._q_is_index_valid(index):
            return
        self.expand(index)
        if depth == 0:
            return
        model = self._q_model
        for row in range(model.rowCount(index)):
            child = model.index(row, 0, index)
            if model.hasChildren(child):
                self.expandRecursively(child, depth - 1 if depth > 0 else -1)

    def _q_t_has_visible_children(self, index):
        model = self._q_model
        if not model.hasChildren(index):
            return False
        if not self._hidden_items:
            return True
        return any(_key_of(model.index(r, 0, index)) not in self._hidden_items for r in range(model.rowCount(index)))

    # Model changes

    def reset(self):
        self._q_t_expanded.clear()
        self._q_t_span.clear()
        self._hidden_items.clear()
        self._q_t_heights.clear()
        self._q_t_valid = False
        super().reset()

    def doItemsLayout(self):
        self._q_t_valid = False
        self._q_t_heights.clear()
        super().doItemsLayout()

    def scheduleDelayedItemsLayout(self):
        self._q_t_valid = False
        self._q_t_schedule()

    def executeDelayedItemsLayout(self):
        if self._q_t_pending:
            self._q_t_pending = False
            self.doItemsLayout()

    def dataChanged(self, top_left, bottom_right, roles=None):
        if top_left.isValid() and bottom_right.isValid():
            parent = top_left.parent()
            for row in range(top_left.row(), bottom_right.row() + 1):
                self._q_t_heights.pop(_key_of(self._q_model.index(row, 0, parent)), None)
        else:
            self._q_t_heights.clear()
        self._q_t_valid = False
        self._q_t_schedule()
        self.viewport().update()

    def rowsInserted(self, parent, start, end):
        self._q_t_valid = False
        self._q_t_schedule()
        self.viewport().update()

    def rowsAboutToBeRemoved(self, parent, start, end):
        self._q_fix_current(parent, start, end)
        super().rowsAboutToBeRemoved(parent, start, end)

    def _q_rows_removed_done(self, parent, first, last):
        self._q_t_valid = False
        self._q_t_schedule()
        self.viewport().update()

    def _q_layout_changed(self):
        self._q_t_heights.clear()
        super()._q_layout_changed()

    def _q_columns_inserted(self, parent, first, last):
        self._q_t_heights.clear()
        self._q_t_valid = False
        super()._q_columns_inserted(parent, first, last)

    def _q_columns_removed(self, parent, first, last):
        self._q_t_heights.clear()
        self._q_t_valid = False
        super()._q_columns_removed(parent, first, last)

    def event(self, event):
        if event.type() in (QEvent.StyleChange, QEvent.FontChange):
            self._q_t_heights.clear()
            self._q_t_valid = False
        return super().event(event)

    def setIconSize(self, size):
        self._q_t_heights.clear()
        self._q_t_valid = False
        super().setIconSize(size)

    # The visible rows

    def _q_t_ensure(self):
        if self._q_t_valid:
            return
        self._q_t_valid = True
        model = self._q_model
        header = self._q_t_header
        hidden, expanded, span = self._hidden_items, self._q_t_expanded, self._q_t_span
        rows = []
        stack = [(self.rootIndex(), 0, 0)]
        while stack:
            parent, row, level = stack.pop()
            count = model.rowCount(parent)
            while row < count:
                index = model.index(row, 0, parent)
                key = _key_of(index)
                row += 1
                if key in hidden:
                    continue
                item = _TRow(index, key, level)
                item.children = model.hasChildren(index)
                item.expanded = item.children and key in expanded
                item.more = row < count
                item.spanning = key in span
                rows.append(item)
                if item.expanded and model.rowCount(index) > 0:
                    stack.append((parent, row, level))
                    stack.append((index, 0, level + 1))
                    break
        option = self.viewOptions() if rows else None
        columns = ([c for c in range(header.count()) if not header.isSectionHidden(c)]
                   if header is not None else [0])
        heights = self._q_t_heights
        uniform = None
        y = 0
        ys = []
        positions = {}
        for number, item in enumerate(rows):
            height = heights.get(item.key)
            if height is None:
                if self._q_t_uniform and uniform is not None:
                    height = uniform
                else:
                    height = 0
                    for column in ([columns[0]] if item.spanning and columns else columns):
                        cell = item.index if column == 0 else item.index.sibling(item.index.row(), column)
                        height = max(height, _hint_of(self, cell, option).height())
                    if self._q_t_uniform:
                        uniform = height
                heights[item.key] = height
            item.height = height
            item.y = y
            ys.append(y)
            positions[item.key] = number
            y += height
        self._q_t_rows = rows
        self._q_t_ys = ys
        self._q_t_pos = positions
        self._q_t_end = y

    def _q_t_row_of(self, index):
        if not index.isValid():
            return -1
        self._q_t_ensure()
        return self._q_t_pos.get(_key_of(index), -1)

    def _q_t_indentation(self, row):
        return (row.level + (1 if self._q_t_decorated else 0)) * self._q_t_indent

    def _q_t_at(self, y):
        """The number of the row at content coordinate `y`, or -1."""
        ys = self._q_t_ys
        number = bisect.bisect_right(ys, y) - 1
        if number < 0 or y < 0:
            return -1
        row = self._q_t_rows[number]
        return number if y < row.y + row.height else -1

    def rowHeight(self, index):
        number = self._q_t_row_of(index)
        return self._q_t_rows[number].height if number >= 0 else 0

    def indexRowSizeHint(self, index):
        header = self._q_t_header
        option = self.viewOptions()
        height = 0
        for column in range(header.count()):
            if not header.isSectionHidden(column):
                height = max(height, _hint_of(self, index.sibling(index.row(), column), option).height())
        return height

    def sizeHintForRow(self, row):
        model, root = self._q_model, self.rootIndex()
        if row < 0 or row >= model.rowCount(root):
            return -1
        return self.indexRowSizeHint(model.index(row, 0, root))

    def sizeHintForColumn(self, column):
        self._q_t_ensure()
        option = self.viewOptions()
        width = 0
        for row in self._q_t_rows:
            index = row.index if column == 0 else row.index.sibling(row.index.row(), column)
            hint = _hint_of(self, index, option).width()
            if column == self._q_t_tree_pos:
                hint += self._q_t_indentation(row)
            width = max(width, hint)
        return width

    # Geometry

    def updateGeometries(self):
        header = self._q_t_header
        if header is None or self._q_t_guard:
            return super().updateGeometries()
        self._q_t_guard = True
        try:
            height = 0
            if not header.isHidden():
                height = max(header.minimumHeight(), header.sizeHint().height())
                height = min(height, header.maximumHeight())
            self.setViewportMargins(0, height, 0, 0)
            geometry = self.viewport().geometry()
            header.setGeometry(QRect(geometry.left(), geometry.top() - height, geometry.width(), height))
            if header.isHidden() and self.isVisible():
                # A hidden widget gets no resize event, so its sections would keep the width they had.
                header._q_layout_children()
                header._q_resize_sections()
            header.updateGeometries()
            self._q_t_update_bars()
        finally:
            self._q_t_guard = False
        super().updateGeometries()

    def _q_t_update_bars(self):
        self._q_t_ensure()
        viewport = self.viewport().size()
        rows = self._q_t_rows
        vbar, hbar = self.verticalScrollBar(), self.horizontalScrollBar()
        header = self._q_t_header
        in_view = 0
        height = 0
        for row in reversed(rows):
            height += row.height
            if height > viewport.height():
                break
            in_view += 1
        if self._q_v_mode == int(QAbstractItemView.ScrollPerItem):
            if rows:
                in_view = max(1, in_view)
            vbar.setRange(0, max(len(rows) - in_view, 0))
            vbar.setPageStep(in_view)
            vbar.setSingleStep(1)
        else:
            vbar.setRange(0, max(self._q_t_end - viewport.height(), 0))
            vbar.setPageStep(viewport.height())
            vbar.setSingleStep(max(viewport.height() // (in_view + 1), 2))
        columns = header.count()
        in_columns = 0
        width = 0
        for visual in range(columns - 1, -1, -1):
            width += header.sectionSize(header.logicalIndex(visual))
            if width > viewport.width():
                break
            in_columns += 1
        if columns:
            in_columns = max(1, in_columns)
        if self._q_h_mode == int(QAbstractItemView.ScrollPerItem):
            hbar.setRange(0, max(columns - in_columns, 0))
            hbar.setPageStep(in_columns)
            hbar.setSingleStep(1)
        else:
            length = header.length()
            extent = viewport.width()
            maximum = self.maximumViewportSize()
            if maximum.width() >= length and vbar.maximum() <= 0:
                extent = maximum.width()
            hbar.setPageStep(extent)
            hbar.setRange(0, max(length - extent, 0))
            hbar.setSingleStep(max(extent // (in_columns + 1), 2))

    def resizeEvent(self, event):
        self._q_t_valid = False
        super().resizeEvent(event)

    def horizontalOffset(self):
        return self._q_t_header.offset()

    def verticalOffset(self):
        self._q_t_ensure()
        value = self.verticalScrollBar().value()
        if self._q_v_mode == int(QAbstractItemView.ScrollPerItem):
            ys = self._q_t_ys
            return ys[min(value, len(ys) - 1)] if ys else 0
        return value

    def scrollContentsBy(self, dx, dy):
        if dx:
            value = self.horizontalScrollBar().value()
            if self._q_h_mode == int(QAbstractItemView.ScrollPerItem):
                self._q_t_header.setOffsetToSectionPosition(value)
            else:
                self._q_t_header.setOffset(value)
        self.viewport().update()
        self.updateEditorGeometries()

    def visualRect(self, index):
        number = self._q_t_row_of(index)
        if number < 0:
            return QRect()
        row = self._q_t_rows[number]
        header = self._q_t_header
        column = index.column()
        if header.isSectionHidden(column):
            return QRect()
        x = 0 if row.spanning else self.columnViewportPosition(column)
        width = header.length() if row.spanning else self.columnWidth(column)
        if column == self._q_t_tree_pos:
            indent = self._q_t_indentation(row)
            x += indent
            width -= indent
        return QRect(x, row.y - self.verticalOffset(), width, row.height)

    def indexAt(self, point):
        self._q_t_ensure()
        number = self._q_t_at(point.y() + self.verticalOffset())
        if number < 0:
            return QModelIndex()
        row = self._q_t_rows[number]
        if row.spanning:
            return row.index
        column = self.columnAt(point.x())
        if column < 0:
            return QModelIndex()
        return row.index if column == 0 else row.index.sibling(row.index.row(), column)

    def _q_t_decoration_at(self, point):
        """The number of the row whose fold arrow strip holds `point`, or -1."""
        self._q_t_ensure()
        if self.columnAt(point.x()) != self._q_t_tree_pos:
            return -1
        number = self._q_t_at(point.y() + self.verticalOffset())
        if number < 0:
            return -1
        row = self._q_t_rows[number]
        if not self._q_t_decorated and row.level == 0:
            return -1
        if not self._q_t_has_visible_children(row.index):
            return -1
        left = self.columnViewportPosition(self._q_t_tree_pos) + self._q_t_indentation(row) - self._q_t_indent
        return number if left <= point.x() < left + self._q_t_indent else -1

    def scrollTo(self, index, hint=None):
        if hint is None:
            hint = QAbstractItemView.EnsureVisible
        hint = int(hint)
        if not self._q_is_index_valid(index):
            return
        parent = index.parent()
        while parent.isValid() and self._q_state == int(QAbstractItemView.NoState) and self._q_t_expandable:
            if not self.isExpanded(parent):
                self.expand(parent)
            parent = parent.parent()
        self.updateGeometries()
        number = self._q_t_row_of(index)
        if number < 0:
            return
        rows = self._q_t_rows
        viewport = self.viewport().size()
        rect = self.visualRect(index)
        row = rows[number]
        above = hint == int(QAbstractItemView.EnsureVisible) and (rect.top() < 0 or viewport.height() < rect.height())
        below = (hint == int(QAbstractItemView.EnsureVisible) and rect.bottom() > viewport.height() - 1
                 and viewport.height() >= rect.height())
        vbar = self.verticalScrollBar()
        if self._q_v_mode == int(QAbstractItemView.ScrollPerItem):
            value = vbar.value()
            if hint == int(QAbstractItemView.PositionAtTop) or above:
                value = number
            elif hint == int(QAbstractItemView.PositionAtBottom) or below:
                total, value = 0, number
                for i in range(number, -1, -1):
                    total += rows[i].height
                    if total > viewport.height():
                        break
                    value = i
            elif hint == int(QAbstractItemView.PositionAtCenter):
                total, value = row.height, number
                half = (viewport.height() - row.height) // 2
                for i in range(number - 1, -1, -1):
                    total += rows[i].height
                    if total - row.height > half:
                        break
                    value = i
            vbar.setValue(value)
        else:
            value = vbar.value()
            if hint == int(QAbstractItemView.PositionAtTop) or above:
                value += rect.top()
            elif hint == int(QAbstractItemView.PositionAtBottom) or below:
                value += min(rect.top(), rect.bottom() - viewport.height() + 1)
            elif hint == int(QAbstractItemView.PositionAtCenter):
                value += rect.top() - (viewport.height() - rect.height()) // 2
            vbar.setValue(value)
        column = index.column()
        header = self._q_t_header
        if self._q_h_mode != int(QAbstractItemView.ScrollPerItem) and not header.isSectionHidden(column):
            left = self.columnViewportPosition(column)
            right = left + self.columnWidth(column)
            hbar = self.horizontalScrollBar()
            if left < 0 or right - left > viewport.width():
                hbar.setValue(hbar.value() + left)
            elif right > viewport.width():
                hbar.setValue(hbar.value() + min(left, right - viewport.width()))
        self.viewport().update()

    # Selection and keys

    def setSelection(self, rect, command):
        if self._q_selection is None or rect.isNull():
            return
        rect = rect.normalized()
        self._q_t_ensure()
        top_left = self.indexAt(QPoint(rect.left(), rect.top()))
        bottom_right = self.indexAt(QPoint(rect.right(), rect.bottom()))
        rows = self._q_t_rows
        if not top_left.isValid() and not bottom_right.isValid():
            if int(command) & _CLEAR:
                self._q_selection.clear()
            return
        if not top_left.isValid() and rows:
            top_left = rows[0].index
        if not bottom_right.isValid() and rows:
            last = self._q_t_header.logicalIndex(self._q_t_header.count() - 1)
            bottom_right = rows[-1].index.sibling(rows[-1].index.row(), last)
        self._q_t_select(top_left, bottom_right, command)

    def _q_t_select(self, top_left, bottom_right, command):
        first, last = self._q_t_row_of(top_left), self._q_t_row_of(bottom_right)
        if first < 0 or last < 0:
            return
        if first > last:
            first, last = last, first
        left, right = sorted((top_left.column(), bottom_right.column()))
        model = self._q_model
        selection = QItemSelection()
        for row in self._q_t_rows[first:last + 1]:
            cell = row.index
            low, high = (0, model.columnCount(cell.parent()) - 1) if row.spanning else (left, right)
            selection.append(_ItemRange(model, cell.parent(), cell.row(), low, cell.row(), high))
        self._q_selection.select(selection, command)

    def selectAll(self):
        if self._q_selection is None:
            return
        self._q_t_ensure()
        mode = self._q_selection_mode
        self._q_selection_mode = int(QAbstractItemView.MultiSelection)
        try:
            rows = self._q_t_rows
            if rows:
                last_column = max(self._q_model.columnCount(rows[-1].index.parent()) - 1, 0)
                self._q_t_select(rows[0].index, rows[-1].index.sibling(rows[-1].index.row(), last_column),
                                 QEnum(_CLEAR | _SELECT | self._q_behavior_flags(), "", "SelectionFlag"))
        finally:
            self._q_selection_mode = mode

    def visualRegionForSelection(self, selection):
        top = bottom = None
        for index in selection.indexes():
            number = self._q_t_row_of(index)
            if number < 0:
                continue
            row = self._q_t_rows[number]
            top = row.y if top is None else min(top, row.y)
            bottom = row.y + row.height if bottom is None else max(bottom, row.y + row.height)
        if top is None:
            return QRegion()
        dy = self.verticalOffset()
        return QRegion(QRect(0, top - dy, self.viewport().width(), bottom - top))

    def _q_t_step(self, number, delta):
        rows = self._q_t_rows
        number += delta
        while 0 <= number < len(rows) and not int(self._q_model.flags(rows[number].index)) & _ENABLED:
            number += delta
        return number if 0 <= number < len(rows) else -1

    def moveCursor(self, action, modifiers):
        self._q_t_ensure()
        rows = self._q_t_rows
        model = self._q_model
        if not rows:
            return QModelIndex()
        current = self.currentIndex()
        move = QAbstractItemView
        if not current.isValid():
            number = self._q_t_step(-1, 1)
            return rows[number].index if number >= 0 else QModelIndex()
        number = self._q_t_row_of(current)
        if number < 0:
            return QModelIndex()
        column = current.column()

        def at(target):
            if target < 0:
                return current
            index = rows[target].index
            return index if column == 0 else index.sibling(index.row(), column)

        row = rows[number]
        if action in (move.MoveNext, move.MoveDown):
            return at(self._q_t_step(number, 1))
        if action in (move.MovePrevious, move.MoveUp):
            return at(self._q_t_step(number, -1))
        if action == move.MoveHome:
            return at(self._q_t_step(-1, 1))
        if action == move.MoveEnd:
            return at(self._q_t_step(len(rows), -1))
        if action in (move.MovePageUp, move.MovePageDown):
            height = self.viewport().height()
            if action == move.MovePageDown:
                target = self._q_t_at(row.y + height)
                if target < 0:
                    target = len(rows) - 1
                if not int(model.flags(rows[target].index)) & _ENABLED:
                    target = self._q_t_step(target, 1)
                    target = target if target >= 0 else len(rows) - 1
            else:
                target = self._q_t_at(row.y - height)
                target = 0 if target < 0 else target
                if not int(model.flags(rows[target].index)) & _ENABLED:
                    target = max(self._q_t_step(target, -1), 0)
            return at(target)
        if action == move.MoveLeft:
            if row.expanded and self._q_t_expandable and self.horizontalScrollBar().value() == \
                    self.horizontalScrollBar().minimum():
                self.collapse(row.index)
            else:
                parent = current.parent()
                if parent.isValid() and parent != self.rootIndex():
                    return parent
            return current
        if action == move.MoveRight:
            if not row.expanded and self._q_t_expandable and self._q_t_has_visible_children(row.index):
                self.expand(row.index)
            elif row.expanded and number + 1 < len(rows) and rows[number + 1].index.parent() == row.index:
                return at(number + 1)
            return current
        return current

    def keyPressEvent(self, event):
        key = event.key()
        current = self.currentIndex()
        if current.isValid() and self._q_state != int(QAbstractItemView.EditingState):
            if key == Qt.Key_Asterisk:
                self.expandRecursively(current)
                event.accept()
                return
            if key == Qt.Key_Plus and self._q_t_expandable:
                self.expand(current)
                event.accept()
                return
            if key == Qt.Key_Minus and self._q_t_expandable:
                self.collapse(current)
                event.accept()
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        if (self._q_state not in (int(QAbstractItemView.NoState), int(QAbstractItemView.EditingState))
                or not self.viewport().rect().contains(pos)):
            return
        number = self._q_t_decoration_at(pos)
        if number < 0:
            super().mousePressEvent(event)
        elif self._q_t_expandable:
            index = self._q_t_rows[number].index
            if self.isExpanded(index):
                self.collapse(index)
            else:
                self.expand(index)

    def mouseReleaseEvent(self, event):
        if self._q_t_decoration_at(event.position().toPoint()) < 0:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if self._q_state != int(QAbstractItemView.NoState) or not self.viewport().rect().contains(pos):
            return
        self._q_t_ensure()
        number = self._q_t_decoration_at(pos)
        if number < 0:
            number = self._q_t_at(pos.y() + self.verticalOffset())
        if number < 0:
            return
        first = self._q_t_rows[number].index
        index = self.indexAt(pos)
        if self._q_pressed._index != index:
            self.mousePressEvent(event)
            return
        self.doubleClicked.emit(index)
        if not index.isValid():
            return
        if self.edit(index, QAbstractItemView.DoubleClicked, event) or self._q_state != int(
                QAbstractItemView.NoState):
            return
        self.activated.emit(index)
        self._q_pressed = QPersistentModelIndex()
        if self._q_t_expandable and self._q_t_double_click and self._q_t_has_visible_children(first):
            if self.isExpanded(first):
                self.collapse(first)
            else:
                self.expand(first)

    # Painting

    def drawBranches(self, painter, rect, index):
        number = self._q_t_row_of(index)
        if number < 0:
            return
        row = self._q_t_rows[number]
        indent = self._q_t_indent
        outer = 0 if self._q_t_decorated else 1
        if row.level < outer:
            return
        option = QStyleOption()
        option.initFrom(self)
        state = int(QStyle.State_Item)
        if self.isEnabled():
            state |= int(QStyle.State_Enabled)
        if row.more:
            state |= int(QStyle.State_Sibling)
        if row.children:
            state |= int(QStyle.State_Children)
        if row.expanded:
            state |= int(QStyle.State_Open)
        option.rect = QRect(rect.right() + 1 - indent, rect.top(), indent, rect.height())
        option.state = _state_enum(state)
        self.style().drawPrimitive(QStyle.PE_IndicatorBranch, option, painter, self)

    def drawRow(self, painter, option, index):
        number = self._q_t_row_of(index)
        if number < 0:
            return
        row = self._q_t_rows[number]
        header = self._q_t_header
        model = self._q_model
        selection = self._q_selection
        current = self.currentIndex()
        hover = self._q_hover._index
        viewport = self.viewport()
        focused = self.hasFocus() or viewport.hasFocus()
        base_state = int(option.state)
        enabled = bool(base_state & int(QStyle.State_Enabled))
        y, height = option.rect.y(), option.rect.height()
        columns = [header.logicalIndex(v) for v in range(header.count())]
        columns = [c for c in columns if not header.isSectionHidden(c)]
        if row.spanning:
            columns = columns[:1]
        style = self.style()
        parent = index.parent()
        features = int(option.features)
        if self._q_alternating and number & 1:
            features |= int(QStyleOptionViewItem.Alternate)
        last = len(columns) - 1
        for position, column in enumerate(columns):
            cell = model.index(index.row(), column, parent)
            if not cell.isValid():
                continue
            x = header.sectionViewportPosition(column)
            width = header.sectionSize(column)
            if row.spanning:
                last_section = header.logicalIndex(header.count() - 1)
                width = header.sectionViewportPosition(last_section) + header.sectionSize(last_section) - x
            opt = QStyleOptionViewItem(option)
            opt.features = QEnum(features, "", "ViewItemFeature")
            state = base_state
            if selection is not None and selection.isSelected(cell):
                state |= int(QStyle.State_Selected)
            if focused and (cell == current or (self._q_t_focus_all and current.isValid()
                                                and current.row() == cell.row()
                                                and current.parent() == cell.parent())):
                state |= int(QStyle.State_HasFocus)
            if cell == hover:
                state |= int(QStyle.State_MouseOver)
            if enabled and not int(model.flags(cell)) & _ENABLED:
                state &= ~int(QStyle.State_Enabled)
            opt.state = _state_enum(state)
            opt.viewItemPosition = (QStyleOptionViewItem.OnlyOne if last == 0 else
                                    QStyleOptionViewItem.Beginning if position == 0 else
                                    QStyleOptionViewItem.End if position == last else QStyleOptionViewItem.Middle)
            opt.rect = QRect(x, y, width, height)
            style.drawPrimitive(QStyle.PE_PanelItemViewRow, opt, painter, self)
            if column == self._q_t_tree_pos:
                indent = self._q_t_indentation(row)
                branches = QRect(x, y, indent, height)
                if indent:
                    painter.save()
                    painter.setClipRect(QRect(x, y, width, height))
                    self.drawBranches(painter, branches, index)
                    painter.restore()
                opt.rect = QRect(x + indent, y, width - indent, height)
            self.itemDelegate(cell).paint(painter, opt, cell)

    def drawTree(self, painter, region):
        self._q_t_ensure()
        rows = self._q_t_rows
        if not rows:
            return
        viewport = self.viewport()
        dy = self.verticalOffset()
        area = region.boundingRect() if hasattr(region, "boundingRect") else region
        first = max(bisect.bisect_right(self._q_t_ys, area.top() + dy) - 1, 0)

        option = self.viewOptions()
        base_state = int(option.state)
        for number in range(first, len(rows)):
            row = rows[number]
            if row.y - dy > area.bottom():
                break
            state = base_state
            if row.expanded:
                state |= int(QStyle.State_Open)
            if row.children:
                state |= int(QStyle.State_Children)
            if row.more:
                state |= int(QStyle.State_Sibling)
            opt = QStyleOptionViewItem(option)
            opt.state = _state_enum(state)
            opt.rect = QRect(0, row.y - dy, viewport.width(), row.height)
            self.drawRow(painter, opt, row.index)

    def paintEvent(self, event):
        self._q_t_ensure()
        viewport = self.viewport()
        painter = QPainter(viewport)
        painter.fillRect(viewport.rect(), self._q_view_palette().brush(QPalette.Base))
        self.drawTree(painter, QRegion(event.rect()))
        painter.end()


class QTreeWidget(QTreeView):
    itemPressed = Signal(object, int)
    itemClicked = Signal(object, int)
    itemDoubleClicked = Signal(object, int)
    itemActivated = Signal(object, int)
    itemEntered = Signal(object, int)
    itemChanged = Signal(object, int)
    itemExpanded = Signal(object)
    itemCollapsed = Signal(object)
    currentItemChanged = Signal(object, object)
    itemSelectionChanged = Signal()

    _model = None

    def __init__(self, parent=None):
        super().__init__(parent)
        model = _TreeModel(self)
        self._model = model
        QTreeView.setModel(self, model)
        self.setSelectionModel(_ItemSelectionModel(model, self))
        self._q_selection_mode = int(QAbstractItemView.SingleSelection)
        self.clicked.connect(self._q_item_clicked)
        self.doubleClicked.connect(self._q_item_double_clicked)
        self.pressed.connect(self._q_item_pressed)
        self.activated.connect(self._q_item_activated)
        self.entered.connect(self._q_item_entered)
        self.expanded.connect(self._q_item_expanded)
        self.collapsed.connect(self._q_item_collapsed)
        model.dataChanged.connect(self._q_item_changed)

    def setModel(self, model):
        if self._model is None:
            QTreeView.setModel(self, model)

    def setSelectionModel(self, selection_model):
        old = self.selectionModel()
        if old is selection_model:
            return
        if isinstance(old, _ItemSelectionModel):
            old.selectionChanged.disconnect(self._q_selection_slot)
            old.currentChanged.disconnect(self._q_current_slot)
        super().setSelectionModel(selection_model)
        if isinstance(selection_model, _ItemSelectionModel):
            selection_model.selectionChanged.connect(self._q_selection_slot)
            selection_model.currentChanged.connect(self._q_current_slot)

    def _q_t_mark(self, index, expand):
        item = index.internalPointer()
        if item is not None:
            item._expanded = expand

    def _q_t_after_span(self, index, span):
        item = index.internalPointer()
        if item is not None:
            item._spanning = span

    # Signals

    @staticmethod
    def _q_item_of(index):
        return index.internalPointer() if index.isValid() else None

    def _q_item_clicked(self, index):
        self.itemClicked.emit(self._q_item_of(index), index.column())

    def _q_item_double_clicked(self, index):
        self.itemDoubleClicked.emit(self._q_item_of(index), index.column())

    def _q_item_pressed(self, index):
        self.itemPressed.emit(self._q_item_of(index), index.column())

    def _q_item_activated(self, index):
        self.itemActivated.emit(self._q_item_of(index), index.column())

    def _q_item_entered(self, index):
        self.itemEntered.emit(self._q_item_of(index), index.column())

    def _q_item_expanded(self, index):
        self.itemExpanded.emit(self._q_item_of(index))

    def _q_item_collapsed(self, index):
        self.itemCollapsed.emit(self._q_item_of(index))

    def _q_item_changed(self, top_left, bottom_right, roles=None):
        if top_left.isValid() and top_left == bottom_right:
            self.itemChanged.emit(self._q_item_of(top_left), top_left.column())

    def _q_selection_slot(self, selected, deselected):
        self.itemSelectionChanged.emit()

    def _q_current_slot(self, current, previous):
        self.currentItemChanged.emit(self._q_item_of(current), self._q_item_of(previous))

    # Items

    def invisibleRootItem(self):
        return self._model._root

    def topLevelItemCount(self):
        return len(self._model._root._children)

    def topLevelItem(self, index):
        return self._model._root.child(index)

    def indexOfTopLevelItem(self, item):
        return self._model._root.indexOfChild(item) if item is not None and item._par is self._model._root else -1

    def addTopLevelItem(self, item):
        self._model._root.addChild(item)

    def addTopLevelItems(self, items):
        self._model._root.addChildren(items)

    def insertTopLevelItem(self, index, item):
        self._model._root.insertChild(index, item)

    def insertTopLevelItems(self, index, items):
        self._model._root.insertChildren(index, items)

    def takeTopLevelItem(self, index):
        return self._model._root.takeChild(index)

    def indexFromItem(self, item, column=0):
        return self._model.index_of(item, column)

    def itemFromIndex(self, index):
        if index.isValid() and index.model() is self._model:
            return index.internalPointer()
        return None

    def clear(self):
        self.selectionModel().clear()
        self._model.clear()

    def columnCount(self):
        return self._model._ncols

    def setColumnCount(self, columns):
        self._model.set_column_count(columns)

    def headerItem(self):
        return self._model._header

    def setHeaderItem(self, item):
        if item is None:
            return
        model = self._model
        old = model._header
        item._view = self
        model._header = item
        old._view = None
        model.headerDataChanged.emit(Qt.Horizontal, 0, max(model._ncols - 1, 0))

    def setHeaderLabels(self, labels):
        if self._model._ncols < len(labels):
            self.setColumnCount(len(labels))
        header = self._model._header
        for column, label in enumerate(labels):
            header.setText(column, label)

    def setHeaderLabel(self, label):
        header = self._model._header
        header.setText(0, label)

    def sortItems(self, column, order=Qt.AscendingOrder):
        self.sortByColumn(column, order)

    def sortColumn(self):
        return self._q_t_header.sortIndicatorSection()

    def findItems(self, text, flags, column=0):
        recursive = bool(int(flags) & int(Qt.MatchRecursive))
        out = []
        stack = list(reversed(self._model._root._children))
        while stack:
            item = stack.pop()
            if _text_matches(item.text(column), text, flags):
                out.append(item)
            if recursive:
                stack.extend(reversed(item._children))
        return out

    def selectedItems(self):
        seen, out = set(), []
        for index in self.selectionModel().selectedIndexes():
            item = index.internalPointer()
            if item is not None and id(item) not in seen:
                seen.add(id(item))
                out.append(item)
        return out

    def currentItem(self):
        return self._q_item_of(self.currentIndex())

    def currentColumn(self):
        index = self.currentIndex()
        return index.column() if index.isValid() else -1

    def setCurrentItem(self, item, column=0, command=None):
        if not isinstance(column, int):
            command, column = column, 0
        index = self._model.index_of(item, column) if item is not None else QModelIndex()
        self.selectionModel().setCurrentIndex(index, self.selectionCommand(index) if command is None else command)

    def itemAbove(self, item):
        number = self._q_t_row_of(self._model.index_of(item))
        return self._q_t_rows[number - 1].index.internalPointer() if number > 0 else None

    def itemBelow(self, item):
        number = self._q_t_row_of(self._model.index_of(item))
        rows = self._q_t_rows
        return rows[number + 1].index.internalPointer() if 0 <= number < len(rows) - 1 else None

    def itemAt(self, *args):
        point = args[0] if len(args) == 1 else QPoint(args[0], args[1])
        return self._q_item_of(self.indexAt(point))

    def visualItemRect(self, item):
        rect = QRect()
        for column in range(self._model._ncols):
            rect = rect.united(self.visualRect(self._model.index_of(item, column)))
        return rect

    def scrollToItem(self, item, hint=QAbstractItemView.EnsureVisible):
        self.scrollTo(self._model.index_of(item, 0), hint)

    def expandItem(self, item):
        self.expand(self._model.index_of(item, 0))

    def collapseItem(self, item):
        self.collapse(self._model.index_of(item, 0))

    def isFirstItemColumnSpanned(self, item):
        return item.isFirstColumnSpanned()

    def setFirstItemColumnSpanned(self, item, span):
        item.setFirstColumnSpanned(span)

    # Editing and item widgets

    def editItem(self, item, column=0):
        self.edit(self._model.index_of(item, column))

    def openPersistentEditor(self, item, column=0):
        if isinstance(item, QModelIndex):
            return super().openPersistentEditor(item)
        super().openPersistentEditor(self._model.index_of(item, column))

    def closePersistentEditor(self, item, column=0):
        if isinstance(item, QModelIndex):
            return super().closePersistentEditor(item)
        super().closePersistentEditor(self._model.index_of(item, column))

    def isPersistentEditorOpen(self, item, column=0):
        if isinstance(item, QModelIndex):
            return super().isPersistentEditorOpen(item)
        return super().isPersistentEditorOpen(self._model.index_of(item, column))

    def setItemWidget(self, item, column, widget):
        self.setIndexWidget(self._model.index_of(item, column), widget)

    def itemWidget(self, item, column):
        return self.indexWidget(self._model.index_of(item, column))

    def removeItemWidget(self, item, column):
        self.setIndexWidget(self._model.index_of(item, column), None)

    # Drag and drop

    def mimeTypes(self):
        return [_MODEL_MIME]

    def mimeData(self, items):
        data = QMimeData()
        data.setData(_MODEL_MIME, b"")
        return data

    def supportedDropActions(self):
        return Qt.CopyAction | Qt.MoveAction

    def dropMimeData(self, parent, index, data, action):
        return False


# Tables

class QTableWidget(QTableView):
    itemPressed = Signal(object)
    itemClicked = Signal(object)
    itemDoubleClicked = Signal(object)
    itemActivated = Signal(object)
    itemEntered = Signal(object)
    itemChanged = Signal(object)
    currentItemChanged = Signal(object, object)
    itemSelectionChanged = Signal()
    cellPressed = Signal(int, int)
    cellClicked = Signal(int, int)
    cellDoubleClicked = Signal(int, int)
    cellActivated = Signal(int, int)
    cellEntered = Signal(int, int)
    cellChanged = Signal(int, int)
    currentCellChanged = Signal(int, int, int, int)

    _model = None
    _prototype = None

    def __init__(self, *args):
        rows = columns = 0
        parent = None
        if len(args) >= 2 and isinstance(args[0], int):
            rows, columns = args[0], args[1]
            parent = args[2] if len(args) > 2 else None
        elif args:
            parent = args[0]
        super().__init__(parent)
        model = _TableModel(rows, columns, self)
        QTableView.setModel(self, model)
        self._model = model
        self._q_wire_selection()
        self.clicked.connect(self._q_cell_clicked)
        self.doubleClicked.connect(self._q_cell_double_clicked)
        self.pressed.connect(self._q_cell_pressed)
        self.activated.connect(self._q_cell_activated)
        self.entered.connect(self._q_cell_entered)
        model.dataChanged.connect(self._q_cell_changed)

    def setModel(self, model):
        if self._model is None:
            QTableView.setModel(self, model)

    def setSelectionModel(self, selection_model):
        old = self.selectionModel()
        if old is selection_model:
            return
        if old is not None and self._model is not None:
            old.selectionChanged.disconnect(self._q_selection_slot)
            old.currentChanged.disconnect(self._q_current_slot)
        super().setSelectionModel(selection_model)
        if selection_model is not None and self._model is not None:
            selection_model.selectionChanged.connect(self._q_selection_slot)
            selection_model.currentChanged.connect(self._q_current_slot)

    def _q_wire_selection(self):
        selection = self.selectionModel()
        selection.selectionChanged.connect(self._q_selection_slot)
        selection.currentChanged.connect(self._q_current_slot)

    # Signals

    def _q_item_at(self, index):
        return self._model.item(index.row(), index.column()) if index.isValid() else None

    def _q_cell_signals(self, index, item_signal, cell_signal):
        if index.isValid():
            item = self._q_item_at(index)
            if item is not None:
                item_signal.emit(item)
            cell_signal.emit(index.row(), index.column())

    def _q_cell_clicked(self, index):
        self._q_cell_signals(index, self.itemClicked, self.cellClicked)

    def _q_cell_double_clicked(self, index):
        self._q_cell_signals(index, self.itemDoubleClicked, self.cellDoubleClicked)

    def _q_cell_pressed(self, index):
        self._q_cell_signals(index, self.itemPressed, self.cellPressed)

    def _q_cell_activated(self, index):
        self._q_cell_signals(index, self.itemActivated, self.cellActivated)

    def _q_cell_entered(self, index):
        self._q_cell_signals(index, self.itemEntered, self.cellEntered)

    def _q_cell_changed(self, top_left, bottom_right, roles=None):
        if top_left.isValid() and top_left == bottom_right:
            item = self._q_item_at(top_left)
            if item is not None:
                self.itemChanged.emit(item)
            self.cellChanged.emit(top_left.row(), top_left.column())

    def _q_selection_slot(self, selected, deselected):
        self.itemSelectionChanged.emit()

    def _q_current_slot(self, current, previous):
        self.currentItemChanged.emit(self._q_item_at(current), self._q_item_at(previous))
        self.currentCellChanged.emit(current.row() if current.isValid() else -1,
                                     current.column() if current.isValid() else -1,
                                     previous.row() if previous.isValid() else -1,
                                     previous.column() if previous.isValid() else -1)

    # Structure

    def rowCount(self):
        return len(self._model._rows)

    def columnCount(self):
        return self._model._ncols

    def setRowCount(self, rows):
        count = len(self._model._rows)
        if rows > count:
            self._model.insert_rows(count, rows - count)
        elif 0 <= rows < count:
            self._model.remove_rows(rows, count - rows)

    def setColumnCount(self, columns):
        count = self._model._ncols
        if columns > count:
            self._model.insert_columns(count, columns - count)
        elif 0 <= columns < count:
            self._model.remove_columns(columns, count - columns)

    def insertRow(self, row):
        self._model.insert_rows(row, 1)

    def insertColumn(self, column):
        self._model.insert_columns(column, 1)

    def removeRow(self, row):
        self._model.remove_rows(row, 1)

    def removeColumn(self, column):
        self._model.remove_columns(column, 1)

    def clear(self):
        self.selectionModel().clear()
        self._model.clear()

    def clearContents(self):
        self.selectionModel().clear()
        self._model.clear_contents()

    # Items

    def item(self, row, column):
        return self._model.item(row, column)

    def setItem(self, row, column, item):
        self._model.set_item(row, column, item)

    def takeItem(self, row, column):
        return self._model.take_item(row, column)

    def row(self, item):
        return item.row() if item is not None and item._view is self else -1

    def column(self, item):
        return item.column() if item is not None and item._view is self else -1

    def indexFromItem(self, item):
        row, column = self._model.position_of(item)
        return self._model.index(row, column)

    def itemFromIndex(self, index):
        return self._q_item_at(index)

    def itemPrototype(self):
        return self._prototype

    def setItemPrototype(self, item):
        self._prototype = item

    def horizontalHeaderItem(self, column):
        items = self._model._hheader
        return items[column] if 0 <= column < len(items) else None

    def verticalHeaderItem(self, row):
        items = self._model._vheader
        return items[row] if 0 <= row < len(items) else None

    def setHorizontalHeaderItem(self, column, item):
        self._model.set_header_item(column, Qt.Horizontal, item)

    def setVerticalHeaderItem(self, row, item):
        self._model.set_header_item(row, Qt.Vertical, item)

    def takeHorizontalHeaderItem(self, column):
        item = self.horizontalHeaderItem(column)
        if item is not None:
            self._model._hheader[column] = None
            item._view = None
            self._model.headerDataChanged.emit(Qt.Horizontal, column, column)
        return item

    def takeVerticalHeaderItem(self, row):
        item = self.verticalHeaderItem(row)
        if item is not None:
            self._model._vheader[row] = None
            item._view = None
            self._model.headerDataChanged.emit(Qt.Vertical, row, row)
        return item

    def setHorizontalHeaderLabels(self, labels):
        for column, label in enumerate(labels):
            if column >= self._model._ncols:
                break
            item = self.horizontalHeaderItem(column)
            if item is not None:
                item.setText(label)
            else:
                self.setHorizontalHeaderItem(column, QTableWidgetItem(label))

    def setVerticalHeaderLabels(self, labels):
        for row, label in enumerate(labels):
            if row >= len(self._model._rows):
                break
            item = self.verticalHeaderItem(row)
            if item is not None:
                item.setText(label)
            else:
                self.setVerticalHeaderItem(row, QTableWidgetItem(label))

    def findItems(self, text, flags):
        return [item for cells in self._model._rows for item in cells
                if item is not None and _text_matches(item.text(), text, flags)]

    def sortItems(self, column, order=Qt.AscendingOrder):
        self.sortByColumn(column, order)

    def visualRow(self, logical):
        return self.verticalHeader().visualIndex(logical)

    def visualColumn(self, logical):
        return self.horizontalHeader().visualIndex(logical)

    # Current and selection

    def currentItem(self):
        return self._q_item_at(self.currentIndex())

    def currentRow(self):
        index = self.currentIndex()
        return index.row() if index.isValid() else -1

    def currentColumn(self):
        index = self.currentIndex()
        return index.column() if index.isValid() else -1

    def setCurrentItem(self, item, command=None):
        index = self.indexFromItem(item) if item is not None else QModelIndex()
        self.selectionModel().setCurrentIndex(index, self.selectionCommand(index) if command is None else command)

    def setCurrentCell(self, row, column, command=None):
        index = self._model.index(row, column)
        self.selectionModel().setCurrentIndex(index, self.selectionCommand(index) if command is None else command)

    def selectedItems(self):
        out = []
        for index in self.selectedIndexes():
            item = self._model.item(index.row(), index.column())
            if item is not None:
                out.append(item)
        return out

    def selectedRanges(self):
        out = []
        for part in self.selectionModel().selection():
            out.append(QTableWidgetSelectionRange(part.top(), part.left(), part.bottom(), part.right()))
        return out

    def setRangeSelected(self, selection_range, select):
        if selection_range.rowCount() <= 0 or selection_range.columnCount() <= 0:
            return
        model = self._model
        top_left = model.index(selection_range.topRow(), selection_range.leftColumn())
        bottom_right = model.index(selection_range.bottomRow(), selection_range.rightColumn())
        if not top_left.isValid() or not bottom_right.isValid():
            return
        command = QItemSelectionModel.Select if select else QItemSelectionModel.Deselect
        self.selectionModel().select(QItemSelection(top_left, bottom_right), command)

    # Geometry

    def itemAt(self, *args):
        point = args[0] if len(args) == 1 else QPoint(args[0], args[1])
        return self._q_item_at(self.indexAt(point))

    def visualItemRect(self, item):
        return self.visualRect(self.indexFromItem(item))

    def scrollToItem(self, item, hint=QAbstractItemView.EnsureVisible):
        self.scrollTo(self.indexFromItem(item), hint)

    # Editing and cell widgets

    def editItem(self, item):
        self.edit(self.indexFromItem(item))

    def openPersistentEditor(self, item):
        if isinstance(item, QModelIndex):
            return super().openPersistentEditor(item)
        super().openPersistentEditor(self.indexFromItem(item))

    def closePersistentEditor(self, item):
        if isinstance(item, QModelIndex):
            return super().closePersistentEditor(item)
        super().closePersistentEditor(self.indexFromItem(item))

    def isPersistentEditorOpen(self, item):
        if isinstance(item, QModelIndex):
            return super().isPersistentEditorOpen(item)
        return super().isPersistentEditorOpen(self.indexFromItem(item))

    def setCellWidget(self, row, column, widget):
        self.setIndexWidget(self._model.index(row, column), widget)

    def cellWidget(self, row, column):
        return self.indexWidget(self._model.index(row, column))

    def removeCellWidget(self, row, column):
        self.setIndexWidget(self._model.index(row, column), None)

    # Drag and drop

    def mimeTypes(self):
        return [_MODEL_MIME]

    def mimeData(self, items):
        data = QMimeData()
        data.setData(_MODEL_MIME, b"")
        return data

    def supportedDropActions(self):
        return Qt.CopyAction | Qt.MoveAction

    def dropMimeData(self, row, column, data, action):
        return False
