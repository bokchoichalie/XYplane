"""Item views: the delegates, the abstract item view, the header view and the table view. The algorithms are those
of Qt's item view framework: selection commands, editing, keyboard movement, section layout and cell painting."""

import bisect

from . import _qss
from ._base import Qt, QEnum, QtBase
from ._core import (QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QObject, QPersistentModelIndex,
                    QTimer, Signal, QAbstractItemModel, QAbstractTableModel)
from ._geom import QPoint, QRect, QSize
from ._gui import QIcon, QKeyEvent, QMouseEvent, QPalette
from ._paint import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap, QRegion
from ._style import (QStyle, QStyleOption, QStyleOptionHeader, QStyleOptionViewItem, has_box, widget_palette)
from ._widget import GUI, QApplication, QWidget
from ._containers import QAbstractScrollArea
from ._controls import QAbstractButton, QFrame

_SEL = QItemSelectionModel
_NO_UPDATE, _CLEAR, _SELECT, _DESELECT, _TOGGLE, _CURRENT, _ROWS, _COLUMNS = 0, 1, 2, 4, 8, 16, 32, 64
_CLEAR_AND_SELECT = _CLEAR | _SELECT
_SELECT_CURRENT = _SELECT | _CURRENT
_TOGGLE_CURRENT = _TOGGLE | _CURRENT

_ITEM_ENABLED = int(Qt.ItemIsEnabled)
_ITEM_SELECTABLE = int(Qt.ItemIsSelectable)
_ITEM_EDITABLE = int(Qt.ItemIsEditable)

# Role numbers: the Qt namespace enum is resolved lazily, and these are hot.
_DISPLAY, _DECORATION, _EDIT, _TOOLTIP, _STATUSTIP, _FONT, _ALIGNMENT, _BACKGROUND, _FOREGROUND, _CHECKSTATE = (
    0, 1, 2, 3, 4, 6, 7, 8, 9, 10)


class _EmptyModel(QAbstractItemModel):
    """The model of a view that has none, as Qt's static empty model."""

    def flags(self, index):
        return Qt.NoItemFlags


_EMPTY_MODEL = None


def _empty_model():
    global _EMPTY_MODEL
    if _EMPTY_MODEL is None:
        _EMPTY_MODEL = _EmptyModel()
    return _EMPTY_MODEL


def _flags_of(model, index):
    return int(model.flags(index))


def _brush_from(value):
    if isinstance(value, QBrush):
        return value
    if isinstance(value, QColor):
        return QBrush(value)
    if isinstance(value, QEnum) and getattr(value, "etype", "") == "GlobalColor":
        return QBrush(QColor(value))
    return None


def _user_property(editor):
    """The (getter, setter) names of the value an editor edits, as its Qt user property."""
    cls = type(editor)
    for getter, setter in (("text", "setText"), ("value", "setValue"), ("currentText", "setCurrentText"),
                           ("isChecked", "setChecked"), ("dateTime", "setDateTime"), ("date", "setDate"),
                           ("time", "setTime"), ("toPlainText", "setPlainText")):
        if getattr(cls, getter, None) is not None and getattr(cls, setter, None) is not None:
            return getter, setter
    return None, None


class QAbstractItemDelegate(QObject):
    commitData = Signal(object)
    closeEditor = Signal(object, object)
    sizeHintChanged = Signal(object)

    def paint(self, painter, option, index):
        pass

    def sizeHint(self, option, index):
        return QSize()

    def createEditor(self, parent, option, index):
        return None

    def destroyEditor(self, editor, index):
        editor.deleteLater()

    def setEditorData(self, editor, index):
        pass

    def setModelData(self, editor, model, index):
        pass

    def updateEditorGeometry(self, editor, option, index):
        pass

    def editorEvent(self, event, model, option, index):
        return False

    def helpEvent(self, event, view, option, index):
        return False

    @staticmethod
    def elidedText(fm, width, mode, text):
        return fm.elidedText(text, mode, width)


class QStyledItemDelegate(QAbstractItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_factory = None

    def itemEditorFactory(self):
        return self._q_factory

    def setItemEditorFactory(self, factory):
        self._q_factory = factory

    def displayText(self, value, locale=None):
        if value is None:
            return ""
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, float):
            return "%g" % value
        return str(value)

    def initStyleOption(self, option, index):
        value = index.data(_FONT)
        if isinstance(value, QFont):
            # Only what was set on the font of the item counts: the rest is the font of the view.
            option.font = value.resolve(option.font)
            option.fontMetrics = QFontMetrics(option.font)
        value = index.data(_ALIGNMENT)
        if value is not None:
            option.displayAlignment = QEnum(int(value), "", "AlignmentFlag")
        brush = _brush_from(index.data(_FOREGROUND))
        if brush is not None:
            option.palette.setBrush(QPalette.Text, brush)
        option.index = index
        value = index.data(_CHECKSTATE)
        if value is not None:
            option.features = QEnum(int(option.features) | int(QStyleOptionViewItem.HasCheckIndicator), "",
                                    "ViewItemFeature")
            option.checkState = Qt.CheckState(int(value))
        value = index.data(_DECORATION)
        if value is not None:
            icon = _icon_of(value, option)
            if icon is not None:
                option.icon = icon
                option.features = QEnum(int(option.features) | int(QStyleOptionViewItem.HasDecoration), "",
                                        "ViewItemFeature")
        value = index.data(_DISPLAY)
        if value is not None:
            option.features = QEnum(int(option.features) | int(QStyleOptionViewItem.HasDisplay), "",
                                    "ViewItemFeature")
            option.text = self.displayText(value, option.locale)
        brush = _brush_from(index.data(_BACKGROUND))
        option.backgroundBrush = brush if brush is not None else QBrush()
        option.styleObject = None

    def _q_widget_style(self, option):
        widget = option.widget
        return widget, (widget.style() if widget is not None else QApplication.style())

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget, style = self._q_widget_style(opt)
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)

    def sizeHint(self, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget, style = self._q_widget_style(opt)
        return style.sizeFromContents(QStyle.CT_ItemViewItem, opt, QSize(), widget)

    def createEditor(self, parent, option, index):
        value = index.data(_EDIT)
        factory = self._q_factory
        if factory is None:
            factory = _default_factory()
        if factory is not None:
            return factory.createEditor(_type_of(value), parent)
        return _fallback_editor(value, parent)

    def setEditorData(self, editor, index):
        getter, setter = _user_property(editor)
        value = index.data(_EDIT)
        if setter is None:
            return
        if setter == "setText":
            value = "" if value is None else str(value)
        getattr(editor, setter)(value)

    def setModelData(self, editor, model, index):
        getter, setter = _user_property(editor)
        if getter is not None:
            model.setData(index, getattr(editor, getter)(), _EDIT)

    def updateEditorGeometry(self, editor, option, index):
        if editor is None:
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget, style = self._q_widget_style(opt)
        opt.showDecorationSelected = True
        geometry = style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget)
        delta = editor.minimumSizeHint().width() - geometry.width()
        if delta > 0:
            if int(opt.direction) == int(Qt.RightToLeft):
                geometry.adjust(-delta, 0, 0, 0)
            else:
                geometry.adjust(0, 0, delta, 0)
        editor.setGeometry(geometry)

    def editorEvent(self, event, model, option, index):
        flags = _flags_of(model, index)
        if not flags & int(Qt.ItemIsUserCheckable) or not option.state & QStyle.State_Enabled \
                or not flags & _ITEM_ENABLED:
            return False
        value = index.data(_CHECKSTATE)
        if value is None:
            return False
        kind = event.type()
        if kind in (QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.MouseButtonPress):
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            widget, style = self._q_widget_style(opt)
            check = style.subElementRect(QStyle.SE_ItemViewItemCheckIndicator, opt, widget)
            if event.button() != Qt.LeftButton or not check.contains(event.position().toPoint()):
                return False
            if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
                return True
        elif kind == QEvent.KeyPress:
            if event.key() not in (Qt.Key_Space, Qt.Key_Select):
                return False
        else:
            return False
        state = int(value)
        if flags & int(Qt.ItemIsUserTristate):
            state = (state + 1) % 3
        else:
            state = int(Qt.Unchecked) if state == int(Qt.Checked) else int(Qt.Checked)
        return bool(model.setData(index, Qt.CheckState(state), _CHECKSTATE))

    def eventFilter(self, obj, event):
        editor = obj
        if not isinstance(editor, QWidget):
            return False
        kind = event.type()
        if kind == QEvent.KeyPress:
            key = event.key()
            if key == Qt.Key_Tab:
                self.commitData.emit(editor)
                self.closeEditor.emit(editor, QAbstractItemDelegate.EditNextItem)
                return True
            if key == Qt.Key_Backtab:
                self.commitData.emit(editor)
                self.closeEditor.emit(editor, QAbstractItemDelegate.EditPreviousItem)
                return True
            if key in (Qt.Key_Enter, Qt.Key_Return):
                if type(editor).__name__ in ("QTextEdit", "QPlainTextEdit"):
                    return False
                has_acceptable = getattr(type(editor), "hasAcceptableInput", None)
                if has_acceptable is not None and not editor.hasAcceptableInput():
                    return False
                QTimer.singleShot(0, lambda: self._q_commit_and_close(editor))
                return False
            if key == Qt.Key_Escape:
                self.closeEditor.emit(editor, QAbstractItemDelegate.RevertModelCache)
                return True
            return False
        if kind == QEvent.FocusOut or (kind == QEvent.Hide and editor.isWindow()):
            focus = QApplication.focusWidget()
            if not editor.isActiveWindow() or focus is not editor:
                widget = focus
                while widget is not None:
                    if widget is editor:
                        return False
                    widget = widget.parentWidget()
                self.commitData.emit(editor)
                self.closeEditor.emit(editor, QAbstractItemDelegate.NoHint)
        elif kind == QEvent.ShortcutOverride:
            if event.key() == Qt.Key_Escape:
                event.accept()
                return True
        return False

    def _q_commit_and_close(self, editor):
        if getattr(editor, "_deleted", False):
            return
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QAbstractItemDelegate.SubmitModelCache)


def _icon_of(value, option):
    if isinstance(value, QIcon):
        return value
    if isinstance(value, QPixmap):
        return QIcon(value)
    if isinstance(value, QColor):
        pixmap = QPixmap(option.decorationSize if option.decorationSize.isValid() else QSize(16, 16))
        pixmap.fill(value)
        return QIcon(pixmap)
    return None


def _type_of(value):
    return type(value) if value is not None else str


def _default_factory():
    """The editor factory of the input module, when it has one."""
    try:
        from . import _inputs
    except ImportError:
        return None
    factory = getattr(_inputs, "QItemEditorFactory", None)
    return factory.defaultFactory() if factory is not None else None


def _fallback_editor(value, parent):
    """The editor Qt's default factory makes, for the types the input module can show."""
    from . import _inputs
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        editor = _inputs.QSpinBox(parent)
        editor.setRange(-2147483647, 2147483647)
        editor.setFrame(False)
        return editor
    if isinstance(value, float):
        editor = _inputs.QDoubleSpinBox(parent)
        editor.setRange(-1.7e308, 1.7e308)
        editor.setDecimals(6)
        editor.setFrame(False)
        return editor
    editor = _inputs.QLineEdit(parent)
    editor.setFrame(False)
    return editor


# The abstract item view

class QAbstractItemView(QAbstractScrollArea):
    clicked = Signal(object)
    doubleClicked = Signal(object)
    pressed = Signal(object)
    activated = Signal(object)
    entered = Signal(object)
    viewportEntered = Signal()
    iconSizeChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_model = None
        self._q_selection = None
        self._q_root = QPersistentModelIndex()
        self._q_delegate = None
        self._q_row_delegates = {}
        self._q_column_delegates = {}
        self._q_edit_triggers = (int(QAbstractItemView.DoubleClicked) | int(QAbstractItemView.EditKeyPressed)
                                 | int(QAbstractItemView.AnyKeyPressed))
        self._q_selection_mode = int(QAbstractItemView.ExtendedSelection)
        self._q_behavior = int(QAbstractItemView.SelectItems)
        self._q_state = int(QAbstractItemView.NoState)
        self._q_h_mode = int(QAbstractItemView.ScrollPerItem)
        self._q_v_mode = int(QAbstractItemView.ScrollPerItem)
        self._q_editors = {}          # (row, column, parent) -> (editor, persistent)
        self._q_editor_index = {}     # id(editor) -> QPersistentModelIndex
        self._q_index_widgets = {}
        self._q_pressed = QPersistentModelIndex()
        self._q_pressed_position = QPoint()
        self._q_pressed_selected = False
        self._q_pressed_modifiers = 0
        self._q_no_selection_on_press = False
        self._q_ctrl_drag_flag = _NO_UPDATE
        self._q_selection_start = QPersistentModelIndex()
        self._q_entered = QPersistentModelIndex()
        self._q_hover = QPersistentModelIndex()
        self._q_auto_scroll = True
        self._q_auto_scroll_margin = 16
        self._q_tab_navigation = False
        self._q_alternating = False
        self._q_icon_size = QSize()
        self._q_elide = int(Qt.ElideRight)
        self._q_search = ""
        self._q_search_time = 0
        self._q_committing = None
        self._q_delayed_edit = None
        self._q_drag_enabled = False
        self._q_drop_indicator = True
        self._q_drag_drop_mode = int(QAbstractItemView.NoDragDrop)
        self._q_drag_overwrite = False
        self._q_default_drop = Qt.CopyAction
        self._q_show_decoration_selected = None
        self._q_in_update_editors = False
        self.setFocusPolicy(Qt.WheelFocus)
        viewport = self.viewport()
        viewport.setBackgroundRole(QPalette.Base)
        viewport.setMouseTracking(True)
        self.horizontalScrollBar().setRange(0, 0)
        self.verticalScrollBar().setRange(0, 0)
        self.setModel(_empty_model())
        self.setItemDelegate(QStyledItemDelegate(self))

    # Model and selection

    def setModel(self, model):
        old = self._q_model
        if model is None:
            model = _empty_model()
        if model is old:
            return
        if old is not None:
            for name, slot in self._q_model_slots():
                getattr(old, name).disconnect(slot)
        self._q_model = model
        for name, slot in self._q_model_slots():
            getattr(model, name).connect(slot)
        self._q_root = QPersistentModelIndex()
        self.setSelectionModel(QItemSelectionModel(model, self))
        self.reset()

    def model(self):
        return self._q_model

    def _q_model_slots(self):
        return (("dataChanged", self._q_data_changed), ("headerDataChanged", self._q_header_changed),
                ("rowsInserted", self._q_rows_inserted), ("rowsAboutToBeRemoved", self._q_rows_about_removed),
                ("rowsRemoved", self._q_rows_removed), ("columnsInserted", self._q_columns_inserted),
                ("columnsRemoved", self._q_columns_removed), ("modelReset", self._q_model_reset),
                ("layoutChanged", self._q_layout_changed))

    def _q_data_changed(self, top_left, bottom_right, roles=None):
        self.dataChanged(top_left, bottom_right, roles if roles is not None else [])

    def _q_header_changed(self, orientation, first, last):
        pass

    def _q_rows_inserted(self, parent, first, last):
        self.rowsInserted(parent, first, last)

    def _q_rows_about_removed(self, parent, first, last):
        self.rowsAboutToBeRemoved(parent, first, last)

    def _q_rows_removed(self, parent, first, last):
        self._q_rows_removed_done(parent, first, last)

    def _q_columns_inserted(self, parent, first, last):
        self.updateGeometries()
        self.viewport().update()

    def _q_columns_removed(self, parent, first, last):
        self.updateGeometries()
        self.viewport().update()

    def _q_model_reset(self):
        self.reset()

    def _q_layout_changed(self):
        self.doItemsLayout()

    def setSelectionModel(self, selection_model):
        old = self._q_selection
        if old is selection_model:
            return
        if old is not None:
            old.selectionChanged.disconnect(self._q_selection_changed)
            old.currentChanged.disconnect(self._q_current_changed)
        self._q_selection = selection_model
        if selection_model is not None:
            selection_model.selectionChanged.connect(self._q_selection_changed)
            selection_model.currentChanged.connect(self._q_current_changed)
        self._q_selection_start = QPersistentModelIndex()

    def selectionModel(self):
        return self._q_selection

    def _q_selection_changed(self, selected, deselected):
        self.selectionChanged(selected, deselected)

    def _q_current_changed(self, current, previous):
        self.currentChanged(current, previous)

    def selectionChanged(self, selected, deselected):
        if self.isVisible() and self.updatesEnabled():
            self.viewport().update(self.visualRegionForSelection(deselected))
            self.viewport().update(self.visualRegionForSelection(selected))

    def currentChanged(self, current, previous):
        if previous.isValid():
            delegate = self.itemDelegate(previous)
            editor = self._q_editor_of(previous)
            if editor is not None and delegate is not None:
                self.commitData(editor)
                if not self._q_is_persistent(editor):
                    self.closeEditor(editor, QAbstractItemDelegate.NoHint)
            if self.isVisible():
                self.update(previous)
        if current.isValid() and not self._q_state == int(QAbstractItemView.EditingState):
            if self._q_auto_scroll:
                self.scrollTo(current)
            if self.isVisible():
                self.update(current)
            if self._q_edit_triggers & int(QAbstractItemView.CurrentChanged):
                self.edit(current, QAbstractItemView.CurrentChanged, None)

    def reset(self):
        for editor, persistent in list(self._q_editors.values()):
            if not persistent:
                self._q_release(editor)
        self._q_editors.clear()
        self._q_editor_index.clear()
        for widget in list(self._q_index_widgets.values()):
            widget.deleteLater()
        self._q_index_widgets.clear()
        self._q_root = QPersistentModelIndex()
        self._q_pressed = QPersistentModelIndex()
        self._q_entered = QPersistentModelIndex()
        self._q_hover = QPersistentModelIndex()
        self._q_selection_start = QPersistentModelIndex()
        self._q_state = int(QAbstractItemView.NoState)
        if self._q_selection is not None:
            self._q_selection.reset()
        self.doItemsLayout()
        self.viewport().update()

    def setRootIndex(self, index):
        if index.isValid() and index.model() is not self._q_model:
            return
        self._q_root = QPersistentModelIndex(index)
        self.doItemsLayout()
        self.viewport().update()

    def rootIndex(self):
        return self._q_root._index if isinstance(self._q_root, QPersistentModelIndex) else QModelIndex()

    def doItemsLayout(self):
        self.updateGeometries()
        self.viewport().update()

    def dataChanged(self, top_left, bottom_right, roles=None):
        if not self.isVisible() or not self.updatesEnabled():
            return
        if top_left == bottom_right:
            self.update(top_left)
            return
        self.viewport().update()

    def rowsInserted(self, parent, start, end):
        self.updateGeometries()
        self.viewport().update()

    def rowsAboutToBeRemoved(self, parent, start, end):
        # Editors of removed rows close first, and the current index moves off them.
        for key, (editor, persistent) in list(self._q_editors.items()):
            index = self._q_editor_index.get(id(editor))
            if index is not None and index.isValid() and index.parent() == parent and start <= index.row() <= end:
                self._q_remove_editor(editor)
                if not persistent:
                    self._q_release(editor)
        self._q_state = int(QAbstractItemView.NoState) if self._q_state == int(QAbstractItemView.EditingState) \
            and not self._q_editors else self._q_state
        self._q_pressed = QPersistentModelIndex()

    def _q_rows_removed_done(self, parent, first, last):
        self.updateGeometries()
        self.viewport().update()

    def updateGeometries(self):
        self.updateEditorGeometries()

    # Selection modes

    def setSelectionMode(self, mode):
        self._q_selection_mode = int(mode)

    def selectionMode(self):
        return QAbstractItemView.SelectionMode(self._q_selection_mode)

    def setSelectionBehavior(self, behavior):
        self._q_behavior = int(behavior)

    def selectionBehavior(self):
        return QAbstractItemView.SelectionBehavior(self._q_behavior)

    def _q_behavior_flags(self):
        if self._q_behavior == int(QAbstractItemView.SelectRows):
            return _ROWS
        if self._q_behavior == int(QAbstractItemView.SelectColumns):
            return _COLUMNS
        return _NO_UPDATE

    def selectionCommand(self, index, event=None):
        mode = self._q_selection_mode
        flags = self._q_behavior_flags()
        selection = self._q_selection
        if mode == int(QAbstractItemView.NoSelection):
            return QEnum(_NO_UPDATE, "", "SelectionFlag")
        if mode == int(QAbstractItemView.SingleSelection):
            kind = event.type() if event is not None else None
            if kind == QEvent.MouseButtonRelease:
                return QEnum(_NO_UPDATE, "", "SelectionFlag")
            if kind == QEvent.MouseButtonPress and int(event.modifiers()) & int(Qt.ControlModifier) \
                    and selection.isSelected(index):
                return QEnum(_DESELECT | flags, "", "SelectionFlag")
            return QEnum(_CLEAR_AND_SELECT | flags, "", "SelectionFlag")
        if mode == int(QAbstractItemView.MultiSelection):
            return QEnum(self._q_multi_command(index, event), "", "SelectionFlag")
        if mode == int(QAbstractItemView.ContiguousSelection):
            return QEnum(self._q_contiguous_command(index, event), "", "SelectionFlag")
        return QEnum(self._q_extended_command(index, event), "", "SelectionFlag")

    def _q_multi_command(self, index, event):
        flags = self._q_behavior_flags()
        if event is not None:
            kind = event.type()
            if kind == QEvent.KeyPress:
                if event.key() == Qt.Key_Space:
                    return _TOGGLE | flags
            elif kind == QEvent.MouseButtonPress:
                if event.button() == Qt.LeftButton:
                    return _TOGGLE | flags
            elif kind == QEvent.MouseMove:
                if int(event.buttons()) & int(Qt.LeftButton):
                    return _TOGGLE_CURRENT | flags
            elif kind == QEvent.MouseButtonRelease:
                return _NO_UPDATE
        return _NO_UPDATE

    def _q_extended_command(self, index, event):
        flags = self._q_behavior_flags()
        modifiers = int(QApplication.keyboardModifiers())
        shift_bit, ctrl_bit = int(Qt.ShiftModifier), int(Qt.ControlModifier)
        selection = self._q_selection
        if event is not None:
            kind = event.type()
            if kind == QEvent.MouseMove:
                modifiers = int(event.modifiers())
                if modifiers & ctrl_bit:
                    return _TOGGLE_CURRENT | flags
            elif kind == QEvent.MouseButtonPress:
                modifiers = int(event.modifiers())
                right = bool(int(event.button()) & int(Qt.RightButton))
                shift, ctrl = bool(modifiers & shift_bit), bool(modifiers & ctrl_bit)
                selected = selection.isSelected(index)
                if (shift or ctrl) and right:
                    return _NO_UPDATE
                if not shift and not ctrl and selected:
                    return _NO_UPDATE
                if not index.isValid() and not right and not shift and not ctrl:
                    return _CLEAR
                if not index.isValid():
                    return _NO_UPDATE
            elif kind == QEvent.MouseButtonRelease:
                modifiers = int(event.modifiers())
                right = bool(int(event.button()) & int(Qt.RightButton))
                shift, ctrl = bool(modifiers & shift_bit), bool(modifiers & ctrl_bit)
                pressed = self._q_pressed
                if (((index == pressed and selection.isSelected(index)) or not index.isValid())
                        and self._q_state != int(QAbstractItemView.DragSelectingState)
                        and not shift and not ctrl and (not right or not index.isValid())):
                    return _CLEAR_AND_SELECT | flags
                return _NO_UPDATE
            elif kind == QEvent.KeyPress:
                modifiers = int(event.modifiers())
                key = event.key()
                if key == Qt.Key_Backtab:
                    modifiers &= ~shift_bit
                if key in (Qt.Key_Backtab, Qt.Key_Down, Qt.Key_Up, Qt.Key_Left, Qt.Key_Right, Qt.Key_Home,
                           Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Tab):
                    if modifiers & ctrl_bit:
                        return _NO_UPDATE
                elif key == Qt.Key_Select:
                    return _TOGGLE | flags
                elif key == Qt.Key_Space:
                    if modifiers & ctrl_bit:
                        return _TOGGLE | flags
                    return _SELECT | flags
        if modifiers & shift_bit:
            return _SELECT_CURRENT | flags
        if modifiers & ctrl_bit:
            return _TOGGLE | flags
        if self._q_state == int(QAbstractItemView.DragSelectingState):
            return _CLEAR | _SELECT | flags
        return _CLEAR_AND_SELECT | flags

    def _q_contiguous_command(self, index, event):
        flags = self._q_extended_command(index, event)
        mask = _CLEAR | _SELECT | _DESELECT | _TOGGLE | _CURRENT
        kind = flags & mask
        if kind in (_SELECT, _TOGGLE):
            flags = (flags & ~mask) | _CLEAR_AND_SELECT
        elif kind == (_TOGGLE | _CURRENT):
            flags = (flags & ~mask) | _SELECT_CURRENT
        return flags

    def currentIndex(self):
        return self._q_selection.currentIndex() if self._q_selection is not None else QModelIndex()

    def setCurrentIndex(self, index):
        if self._q_selection is not None and self._q_is_enabled(index):
            command = self.selectionCommand(index, None)
            self._q_selection.setCurrentIndex(index, command)
            self._q_selection_start = QPersistentModelIndex(index)

    def selectedIndexes(self):
        if self._q_selection is None:
            return []
        return [i for i in self._q_selection.selectedIndexes() if not self.isIndexHidden(i)]

    def selectAll(self):
        mode = self._q_selection_mode
        if mode in (int(QAbstractItemView.NoSelection), int(QAbstractItemView.SingleSelection)):
            return
        if mode == int(QAbstractItemView.ExtendedSelection) or mode == int(QAbstractItemView.MultiSelection) \
                or mode == int(QAbstractItemView.ContiguousSelection):
            model = self._q_model
            root = self.rootIndex()
            rows, columns = model.rowCount(root), model.columnCount(root)
            if rows and columns:
                self._q_selection.select(QItemSelection(model.index(0, 0, root),
                                                        model.index(rows - 1, columns - 1, root)),
                                         QEnum(_SELECT | self._q_behavior_flags(), "", "SelectionFlag"))

    def clearSelection(self):
        if self._q_selection is not None:
            self._q_selection.clearSelection()

    def _q_is_enabled(self, index):
        return (index.isValid() and index.model() is self._q_model
                and bool(_flags_of(self._q_model, index) & _ITEM_ENABLED))

    def _q_is_index_valid(self, index):
        return index.isValid() and index.model() is self._q_model

    def _q_selection_allowed(self, index):
        mode = self._q_selection_mode
        if mode == int(QAbstractItemView.NoSelection):
            return False
        if mode == int(QAbstractItemView.SingleSelection):
            return index.isValid()
        return True

    # Delegates

    def setItemDelegate(self, delegate):
        if delegate is self._q_delegate:
            return
        old = self._q_delegate
        if old is not None and old not in self._q_row_delegates.values() \
                and old not in self._q_column_delegates.values():
            self._q_disconnect_delegate(old)
        self._q_delegate = delegate
        self._q_connect_delegate(delegate)
        self.viewport().update()
        self.doItemsLayout()

    def itemDelegate(self, index=None):
        if index is None:
            return self._q_delegate
        return self._q_delegate_for(index.row(), index.column())

    def itemDelegateForIndex(self, index):
        return self._q_delegate_for(index.row(), index.column())

    def setItemDelegateForRow(self, row, delegate):
        old = self._q_row_delegates.pop(row, None)
        if old is not None:
            self._q_disconnect_delegate(old)
        if delegate is not None:
            self._q_row_delegates[row] = delegate
            self._q_connect_delegate(delegate)
        self.viewport().update()
        self.doItemsLayout()

    def itemDelegateForRow(self, row):
        return self._q_row_delegates.get(row)

    def setItemDelegateForColumn(self, column, delegate):
        old = self._q_column_delegates.pop(column, None)
        if old is not None:
            self._q_disconnect_delegate(old)
        if delegate is not None:
            self._q_column_delegates[column] = delegate
            self._q_connect_delegate(delegate)
        self.viewport().update()
        self.doItemsLayout()

    def itemDelegateForColumn(self, column):
        return self._q_column_delegates.get(column)

    def _q_delegate_for(self, row, column):
        if self._q_row_delegates:
            delegate = self._q_row_delegates.get(row)
            if delegate is not None:
                return delegate
        if self._q_column_delegates:
            delegate = self._q_column_delegates.get(column)
            if delegate is not None:
                return delegate
        return self._q_delegate

    def _q_connect_delegate(self, delegate):
        if delegate is None:
            return
        delegate.closeEditor.connect(self._q_delegate_close)
        delegate.commitData.connect(self._q_delegate_commit)
        delegate.sizeHintChanged.connect(self._q_size_hint_changed)

    def _q_disconnect_delegate(self, delegate):
        delegate.closeEditor.disconnect(self._q_delegate_close)
        delegate.commitData.disconnect(self._q_delegate_commit)
        delegate.sizeHintChanged.disconnect(self._q_size_hint_changed)

    def _q_delegate_close(self, editor, hint):
        self.closeEditor(editor, hint)

    def _q_delegate_commit(self, editor):
        self.commitData(editor)

    def _q_size_hint_changed(self, index):
        self.doItemsLayout()

    # View options

    def viewOptions(self):
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        return option

    def initViewItemOption(self, option):
        option.initFrom(self)
        # Focus belongs to one item, which the view marks when it draws that item.
        state = int(option.state) & ~int(QStyle.State_MouseOver) & ~int(QStyle.State_HasFocus)
        if not self.hasFocus():
            state &= ~int(QStyle.State_Active)
        option.state = QEnum(state, "", "StateFlag")
        option.font = self.font()
        option.fontMetrics = self.fontMetrics()
        option.decorationSize = self.iconSize() if self._q_icon_size.isValid() else QSize(
            *([self.style().pixelMetric(QStyle.PM_SmallIconSize, None, self)] * 2))
        option.decorationPosition = QStyleOptionViewItem.Left
        option.decorationAlignment = Qt.AlignCenter
        option.displayAlignment = Qt.AlignLeft | Qt.AlignVCenter
        option.textElideMode = Qt.TextElideMode(self._q_elide)
        option.rect = QRect()
        option.showDecorationSelected = bool(self.style().styleHint(QStyle.SH_ItemView_ShowDecorationSelected,
                                                                     None, self))
        if self._q_alternating:
            option.features = QEnum(int(option.features) | int(QStyleOptionViewItem.Alternate), "",
                                    "ViewItemFeature")
        option.locale = self.locale()
        option.widget = self
        option.palette = self._q_view_palette()
        if not self.isEnabled() or not self.viewport().isEnabled():
            option.state = QEnum(int(option.state) & ~int(QStyle.State_Enabled), "", "StateFlag")

    def _q_view_palette(self):
        return widget_palette(self)

    def setIconSize(self, size):
        if size == self._q_icon_size:
            return
        self._q_icon_size = QSize(size)
        self.iconSizeChanged.emit(size)
        self.updateGeometries()
        self.doItemsLayout()

    def iconSize(self):
        return QSize(self._q_icon_size)

    def setTextElideMode(self, mode):
        self._q_elide = int(mode)

    def textElideMode(self):
        return Qt.TextElideMode(self._q_elide)

    def setAlternatingRowColors(self, enable):
        self._q_alternating = bool(enable)
        self.viewport().update()

    def alternatingRowColors(self):
        return self._q_alternating

    def setAutoScroll(self, enable):
        self._q_auto_scroll = bool(enable)

    def hasAutoScroll(self):
        return self._q_auto_scroll

    def setAutoScrollMargin(self, margin):
        self._q_auto_scroll_margin = int(margin)

    def autoScrollMargin(self):
        return self._q_auto_scroll_margin

    def setTabKeyNavigation(self, enable):
        self._q_tab_navigation = bool(enable)

    def tabKeyNavigation(self):
        return self._q_tab_navigation

    def setEditTriggers(self, triggers):
        self._q_edit_triggers = int(triggers)

    def editTriggers(self):
        return self._q_edit_triggers

    def setHorizontalScrollMode(self, mode):
        mode = int(mode)
        if mode == self._q_h_mode:
            return
        self._q_h_mode = mode
        self.horizontalScrollModeChanged(mode)
        self.updateGeometries()
        self.viewport().update()

    def horizontalScrollMode(self):
        return QAbstractItemView.ScrollMode(self._q_h_mode)

    def setVerticalScrollMode(self, mode):
        mode = int(mode)
        if mode == self._q_v_mode:
            return
        self._q_v_mode = mode
        self.verticalScrollModeChanged(mode)
        self.updateGeometries()
        self.viewport().update()

    def verticalScrollMode(self):
        return QAbstractItemView.ScrollMode(self._q_v_mode)

    def horizontalScrollModeChanged(self, mode):
        pass

    def verticalScrollModeChanged(self, mode):
        pass

    def setDragEnabled(self, enable):
        self._q_drag_enabled = bool(enable)

    def dragEnabled(self):
        return self._q_drag_enabled

    def setDropIndicatorShown(self, enable):
        self._q_drop_indicator = bool(enable)

    def showDropIndicator(self):
        return self._q_drop_indicator

    def setDragDropMode(self, mode):
        self._q_drag_drop_mode = int(mode)
        mode = self._q_drag_drop_mode
        self._q_drag_enabled = mode in (int(QAbstractItemView.DragOnly), int(QAbstractItemView.DragDrop),
                                        int(QAbstractItemView.InternalMove))
        self.setAcceptDrops(mode in (int(QAbstractItemView.DropOnly), int(QAbstractItemView.DragDrop),
                                     int(QAbstractItemView.InternalMove)))

    def dragDropMode(self):
        return QAbstractItemView.DragDropMode(self._q_drag_drop_mode)

    def setDragDropOverwriteMode(self, overwrite):
        self._q_drag_overwrite = bool(overwrite)

    def dragDropOverwriteMode(self):
        return self._q_drag_overwrite

    def setDefaultDropAction(self, action):
        self._q_default_drop = action

    def defaultDropAction(self):
        return self._q_default_drop

    def state(self):
        return self._q_state

    def setState(self, state):
        self._q_state = int(state)

    # Geometry and scrolling: the derived views answer these

    def visualRect(self, index):
        raise NotImplementedError

    def scrollTo(self, index, hint=None):
        raise NotImplementedError

    def indexAt(self, point):
        raise NotImplementedError

    def moveCursor(self, action, modifiers):
        raise NotImplementedError

    def horizontalOffset(self):
        raise NotImplementedError

    def verticalOffset(self):
        raise NotImplementedError

    def isIndexHidden(self, index):
        raise NotImplementedError

    def setSelection(self, rect, flags):
        raise NotImplementedError

    def visualRegionForSelection(self, selection):
        raise NotImplementedError

    def startDrag(self, actions):
        pass

    def sizeHintForRow(self, row):
        model = self._q_model
        root = self.rootIndex()
        if row < 0 or row >= model.rowCount(root):
            return -1
        option = self.viewOptions()
        height = 0
        for column in range(model.columnCount(root)):
            index = model.index(row, column, root)
            if self.isIndexHidden(index):
                continue
            hint = self._q_widget_or_delegate_hint(index, option)
            height = max(height, hint.height())
        return height

    def sizeHintForColumn(self, column):
        model = self._q_model
        root = self.rootIndex()
        if column < 0 or column >= model.columnCount(root):
            return -1
        option = self.viewOptions()
        width = 0
        for row in range(model.rowCount(root)):
            index = model.index(row, column, root)
            if self.isIndexHidden(index):
                continue
            width = max(width, self._q_widget_or_delegate_hint(index, option).width())
        return width

    def sizeHintForIndex(self, index):
        if not self._q_is_index_valid(index):
            return QSize()
        return self._q_widget_or_delegate_hint(index, self.viewOptions())

    def _q_widget_or_delegate_hint(self, index, option):
        widget = self.indexWidget(index)
        if widget is not None:
            return widget.sizeHint()
        delegate = self.itemDelegate(index)
        return delegate.sizeHint(option, index) if delegate is not None else QSize()

    def update(self, index=None):
        if index is None or isinstance(index, (QRect, QPoint)) or not isinstance(index, QModelIndex):
            if index is None:
                super().update()
            else:
                super().update(index)
            return
        if index.isValid():
            rect = self.visualRect(index)
            if rect.isValid():
                self.viewport().update(rect)

    def keyboardSearch(self, search):
        if not search or self._q_model.rowCount(self.rootIndex()) == 0:
            return
        now = GUI.now()
        if now - self._q_search_time > 400 * 1.0 / 1000 * 1000:
            self._q_search = ""
        self._q_search_time = now
        self._q_search += search
        start = self.currentIndex()
        model = self._q_model
        root = self.rootIndex()
        rows = model.rowCount(root)
        begin = start.row() if start.isValid() else 0
        if len(self._q_search) == 1 and start.isValid():
            begin += 1
        needle = self._q_search.lower()
        for step in range(rows):
            row = (begin + step) % rows
            index = model.index(row, start.column() if start.isValid() else 0, root)
            text = index.data(_DISPLAY)
            if text is not None and str(text).lower().startswith(needle) and self._q_is_enabled(index):
                self.setCurrentIndex(index)
                return

    # Editing

    def edit(self, index, trigger=None, event=None):
        if trigger is None:
            if not self._q_is_index_valid(index):
                return None
            self.edit(index, QAbstractItemView.AllEditTriggers, None)
            return None
        if not self._q_is_index_valid(index):
            return False
        trigger = int(trigger)
        if self._q_editor_of(index) is not None:
            editor = self._q_editor_of(index)
            if editor.focusPolicy() == Qt.NoFocus:
                return False
            editor.setFocus()
            return True
        if trigger == int(QAbstractItemView.DoubleClicked):
            self._q_stop_delayed_edit()
        elif trigger == int(QAbstractItemView.CurrentChanged):
            self._q_stop_delayed_edit()
        if self._q_send_delegate_event(index, event):
            self.update(index)
            return True
        if not self._q_should_edit(trigger, index):
            return False
        if self._q_delayed_edit is not None:
            return False
        if trigger == int(QAbstractItemView.SelectedClicked):
            persistent = QPersistentModelIndex(index)
            self._q_delayed_edit = QTimer.singleShot(QApplication.doubleClickInterval(),
                                                     lambda: self._q_delayed_edit_fire(persistent))
            return False
        forward = event if self._q_should_forward(trigger, event) else None
        return self._q_open_editor(index, forward)

    def _q_host_ime(self):
        # A composition has no key press to start the editor with. The page then types into that editor.
        self.edit(self.currentIndex(), QAbstractItemView.AnyKeyPressed, None)

    def _q_stop_delayed_edit(self):
        self._q_delayed_edit = None

    def _q_delayed_edit_fire(self, persistent):
        if self._q_delayed_edit is None:
            return
        self._q_delayed_edit = None
        if persistent.isValid() and self._q_should_edit(int(QAbstractItemView.AllEditTriggers), persistent._index):
            self._q_open_editor(persistent._index, None)

    def _q_should_edit(self, trigger, index):
        if not index.isValid():
            return False
        flags = _flags_of(self._q_model, index)
        if not flags & _ITEM_EDITABLE or not flags & _ITEM_ENABLED:
            return False
        if self._q_state == int(QAbstractItemView.EditingState):
            return False
        if self._q_editor_of(index) is not None:
            return False
        if trigger == int(QAbstractItemView.AllEditTriggers):
            return True
        if (trigger & self._q_edit_triggers) == int(QAbstractItemView.SelectedClicked) \
                and not self._q_selection.isSelected(index):
            return False
        return bool(trigger & self._q_edit_triggers)

    def _q_should_forward(self, trigger, event):
        if event is None or (trigger & self._q_edit_triggers) != int(QAbstractItemView.AnyKeyPressed):
            return False
        return event.type() in (QEvent.KeyPress, QEvent.MouseButtonDblClick, QEvent.MouseButtonPress,
                                QEvent.MouseButtonRelease, QEvent.MouseMove)

    def _q_send_delegate_event(self, index, event):
        if event is None:
            return False
        options = self.viewOptions()
        options.rect = self.visualRect(index)
        if index == self.currentIndex():
            options.state = QEnum(int(options.state) | int(QStyle.State_HasFocus), "", "StateFlag")
        delegate = self.itemDelegate(index)
        return bool(delegate is not None and delegate.editorEvent(event, self._q_model, options, index))

    def _q_open_editor(self, index, event):
        options = self.viewOptions()
        options.rect = self.visualRect(index)
        if index == self.currentIndex():
            options.state = QEnum(int(options.state) | int(QStyle.State_HasFocus), "", "StateFlag")
        editor = self._q_editor_for(index, options)
        if editor is None:
            return False
        self.setState(QAbstractItemView.EditingState)
        editor.show()
        editor.setFocus()
        if event is not None:
            QApplication.sendEvent(editor.focusProxy() or editor, event)
        return True

    def _q_editor_for(self, index, options):
        editor = self._q_editor_of(index)
        if editor is not None:
            return editor
        delegate = self.itemDelegate(index)
        if delegate is None:
            return None
        editor = delegate.createEditor(self.viewport(), options, index)
        if editor is None:
            return None
        editor.installEventFilter(delegate)
        delegate.updateEditorGeometry(editor, options, index)
        delegate.setEditorData(editor, index)
        self._q_add_editor(index, editor, False)
        focus = editor
        while focus.focusProxy() is not None:
            focus = focus.focusProxy()
        select_all = getattr(type(focus), "selectAll", None)
        if select_all is not None:
            focus.selectAll()
        return editor

    def _q_key(self, index):
        return (index.row(), index.column(), index.parent().row(), index.parent().column())

    def _q_add_editor(self, index, editor, persistent):
        self._q_editors[self._q_key(index)] = (editor, persistent)
        self._q_editor_index[id(editor)] = QPersistentModelIndex(index)

    def _q_editor_of(self, index):
        if not self._q_editors:
            return None
        entry = self._q_editors.get(self._q_key(index))
        return entry[0] if entry is not None else None

    def _q_is_persistent(self, editor):
        for entry in self._q_editors.values():
            if entry[0] is editor:
                return entry[1]
        return False

    def _q_index_for_editor(self, editor):
        persistent = self._q_editor_index.get(id(editor))
        return persistent._index if persistent is not None else QModelIndex()

    def _q_remove_editor(self, editor):
        index = self._q_editor_index.pop(id(editor), None)
        for key, entry in list(self._q_editors.items()):
            if entry[0] is editor:
                del self._q_editors[key]

    def _q_release(self, editor):
        index = self._q_editor_index.get(id(editor))
        self._q_editor_index.pop(id(editor), None)
        index = index._index if index is not None else QModelIndex()
        delegate = self.itemDelegate(index) if index.isValid() else self._q_delegate
        if delegate is not None:
            editor.removeEventFilter(delegate)
            delegate.destroyEditor(editor, index)
        else:
            editor.deleteLater()

    def openPersistentEditor(self, index):
        if not self._q_is_index_valid(index):
            return
        options = self.viewOptions()
        options.rect = self.visualRect(index)
        if index == self.currentIndex():
            options.state = QEnum(int(options.state) | int(QStyle.State_HasFocus), "", "StateFlag")
        editor = self._q_editor_for(index, options)
        if editor is None:
            return
        self._q_editors[self._q_key(index)] = (editor, True)
        editor.show()

    def closePersistentEditor(self, index):
        editor = self._q_editor_of(index)
        if editor is not None and self._q_is_persistent(editor):
            self._q_remove_editor(editor)
            self._q_release(editor)

    def isPersistentEditorOpen(self, index):
        editor = self._q_editor_of(index)
        return editor is not None and self._q_is_persistent(editor)

    def indexWidget(self, index):
        return self._q_index_widgets.get(self._q_key(index))

    def setIndexWidget(self, index, widget):
        if not self._q_is_index_valid(index):
            return
        key = self._q_key(index)
        old = self._q_index_widgets.pop(key, None)
        if old is not None:
            old.deleteLater()
        if widget is not None:
            widget.setParent(self.viewport())
            self._q_index_widgets[key] = widget
            self.updateEditorGeometries()
            widget.show()

    def commitData(self, editor):
        if editor is None or self._q_committing is not None:
            return
        index = self._q_index_for_editor(editor)
        if not index.isValid():
            return
        self._q_committing = editor
        delegate = self.itemDelegate(index)
        editor.removeEventFilter(delegate)
        delegate.setModelData(editor, self._q_model, index)
        editor.installEventFilter(delegate)
        self._q_committing = None

    def closeEditor(self, editor, hint):
        if editor is not None:
            persistent = self._q_is_persistent(editor)
            had_focus = editor.hasFocus()
            index = self._q_index_for_editor(editor)
            if not index.isValid():
                return
            if not persistent:
                self.setState(QAbstractItemView.NoState)
                editor.removeEventFilter(self.itemDelegate(index))
                self._q_remove_editor(editor)
            if had_focus:
                if self.focusPolicy() != Qt.NoFocus:
                    self.setFocus()
                else:
                    editor.clearFocus()
            if not persistent:
                delegate = self.itemDelegate(index)
                if delegate is not None:
                    delegate.destroyEditor(editor, index)
                else:
                    editor.deleteLater()
                self._q_editor_index.pop(id(editor), None)
        flags = _NO_UPDATE
        if self._q_selection_mode != int(QAbstractItemView.NoSelection):
            flags = _CLEAR_AND_SELECT | self._q_behavior_flags()
        hint = int(hint)
        if hint in (int(QAbstractItemDelegate.EditNextItem), int(QAbstractItemDelegate.EditPreviousItem)):
            action = QAbstractItemView.MoveNext if hint == int(QAbstractItemDelegate.EditNextItem) \
                else QAbstractItemView.MovePrevious
            index = self.moveCursor(action, Qt.NoModifier)
            if index.isValid():
                self._q_selection.setCurrentIndex(index, QEnum(flags, "", "SelectionFlag"))
                if not self._q_edit_triggers & int(QAbstractItemView.CurrentChanged):
                    self.edit(index)
        elif hint == int(QAbstractItemDelegate.SubmitModelCache):
            self._q_model.submit() if hasattr(type(self._q_model), "submit") else None
        elif hint == int(QAbstractItemDelegate.RevertModelCache):
            self._q_model.revert() if hasattr(type(self._q_model), "revert") else None

    def updateEditorGeometries(self):
        if self._q_in_update_editors or not (self._q_editors or self._q_index_widgets):
            return
        self._q_in_update_editors = True
        try:
            options = self.viewOptions()
            for key, (editor, persistent) in list(self._q_editors.items()):
                index = self._q_index_for_editor(editor)
                if not index.isValid():
                    continue
                if self.isIndexHidden(index):
                    editor.hide()
                    continue
                options.rect = self.visualRect(index)
                if options.rect.isValid():
                    editor.show()
                    delegate = self.itemDelegate(index)
                    if delegate is not None:
                        delegate.updateEditorGeometry(editor, options, index)
                else:
                    editor.hide()
            model = self._q_model
            for key, widget in list(self._q_index_widgets.items()):
                index = model.index(key[0], key[1], model.index(key[2], key[3]) if key[2] >= 0 else QModelIndex())
                if not index.isValid() or self.isIndexHidden(index):
                    widget.hide()
                    continue
                rect = self.visualRect(index)
                if rect.isValid():
                    widget.setGeometry(rect)
                    widget.show()
                else:
                    widget.hide()
        finally:
            self._q_in_update_editors = False

    # Events

    def viewportEvent(self, event):
        kind = event.type()
        if kind == QEvent.Leave:
            self._q_set_hover(QModelIndex())
            self._q_entered = QPersistentModelIndex()
        return super().viewportEvent(event)

    def _q_set_hover(self, index):
        if index == (self._q_hover._index if isinstance(self._q_hover, QPersistentModelIndex) else QModelIndex()):
            return
        old = self._q_hover._index
        self._q_hover = QPersistentModelIndex(index)
        if old.isValid():
            self.update(old)
        if index.isValid():
            self.update(index)

    def _q_check_mouse_move(self, index):
        if self._q_entered._index != index:
            if index.isValid():
                self.entered.emit(index)
            else:
                self.viewportEntered.emit()
            self._q_entered = QPersistentModelIndex(index)

    def _q_pressed_index(self):
        return self._q_pressed._index

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        index = self.indexAt(pos)
        selection = self._q_selection
        if selection is None or (self._q_state == int(QAbstractItemView.EditingState)
                                 and self._q_editor_of(index) is not None):
            return
        self._q_pressed_selected = selection.isSelected(index)
        self._q_pressed = QPersistentModelIndex(index)
        self._q_pressed_modifiers = int(event.modifiers())
        command = int(self.selectionCommand(index, event))
        self._q_no_selection_on_press = command == _NO_UPDATE or not index.isValid()
        offset = QPoint(self.horizontalOffset(), self.verticalOffset())
        if not command & _CURRENT:
            self._q_pressed_position = pos + offset
            self._q_selection_start = QPersistentModelIndex(index)
        elif not self._q_selection_start.isValid():
            self._q_selection_start = QPersistentModelIndex(self.currentIndex())
        if self.edit(index, QAbstractItemView.NoEditTriggers, event):
            return
        if index.isValid() and self._q_is_enabled(index):
            auto = self._q_auto_scroll
            self._q_auto_scroll = False
            selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
            self._q_auto_scroll = auto
            if command & _TOGGLE:
                command &= ~_TOGGLE
                selected = index in selection.selectedIndexes()
                self._q_ctrl_drag_flag = _DESELECT if selected else _SELECT
                command |= self._q_ctrl_drag_flag
            if not command & _CURRENT:
                self.setSelection(QRect(pos, QSize(1, 1)), QEnum(command, "", "SelectionFlag"))
            else:
                start = self._q_selection_start._index
                rect = QRect(self.visualRect(start).center(), pos)
                self.setSelection(rect, QEnum(command, "", "SelectionFlag"))
            self.pressed.emit(index)
        else:
            selection.select(QModelIndex(), QItemSelectionModel.Select)

    def mouseMoveEvent(self, event):
        bottom_right = event.position().toPoint()
        state = self._q_state
        if state in (int(QAbstractItemView.ExpandingState), int(QAbstractItemView.CollapsingState)):
            return
        if state == int(QAbstractItemView.DraggingState):
            top_left = self._q_pressed_position - QPoint(self.horizontalOffset(), self.verticalOffset())
            if (top_left - bottom_right).manhattanLength() > QApplication.startDragDistance():
                self._q_pressed = QPersistentModelIndex()
                self.startDrag(Qt.CopyAction)
                self.setState(QAbstractItemView.NoState)
            return
        index = self.indexAt(bottom_right)
        if not (int(event.buttons()) & int(Qt.LeftButton)):
            self._q_set_hover(index)
        pressed = self._q_pressed._index
        if (state == int(QAbstractItemView.EditingState) and self._q_editor_of(pressed) is not None) \
                or self.edit(index, QAbstractItemView.NoEditTriggers, event):
            return
        if self._q_selection_mode != int(QAbstractItemView.SingleSelection):
            top_left = self._q_pressed_position - QPoint(self.horizontalOffset(), self.verticalOffset())
        else:
            top_left = bottom_right
        self._q_check_mouse_move(index)
        if pressed.isValid() and self._q_drag_enabled and self._q_state != int(
                QAbstractItemView.DragSelectingState) and int(event.buttons()) != 0 \
                and self._q_selected_draggable():
            self.setState(QAbstractItemView.DraggingState)
            return
        if int(event.buttons()) & int(Qt.LeftButton) and self._q_selection_allowed(index) \
                and self._q_selection is not None:
            self.setState(QAbstractItemView.DragSelectingState)
            command = int(self.selectionCommand(index, event))
            if self._q_ctrl_drag_flag != _NO_UPDATE and command & _TOGGLE:
                command &= ~_TOGGLE
                command |= self._q_ctrl_drag_flag
            left, right = min(top_left.x(), bottom_right.x()), max(top_left.x(), bottom_right.x())
            top, bottom = min(top_left.y(), bottom_right.y()), max(top_left.y(), bottom_right.y())
            self.setSelection(QRect(left, top, right - left + 1, bottom - top + 1),
                              QEnum(command, "", "SelectionFlag"))
            if index.isValid() and index != self._q_selection.currentIndex() and self._q_is_enabled(index):
                self._q_selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)

    def _q_selected_draggable(self):
        model = self._q_model
        return [i for i in self.selectedIndexes() if _flags_of(model, i) & int(Qt.ItemIsDragEnabled)]

    def mouseReleaseEvent(self, event):
        pos = event.position().toPoint()
        index = self.indexAt(pos)
        if self._q_state == int(QAbstractItemView.EditingState):
            if self._q_is_index_valid(index) and self._q_is_enabled(index) \
                    and self._q_send_delegate_event(index, event):
                self.update(index)
            return
        pressed = self._q_pressed._index
        click = index == pressed and index.isValid()
        selected_clicked = click and event.button() == Qt.LeftButton and self._q_pressed_selected
        trigger = QAbstractItemView.SelectedClicked if selected_clicked else QAbstractItemView.NoEditTriggers
        edited = self.edit(index, trigger, event) if click else False
        self._q_ctrl_drag_flag = _NO_UPDATE
        if self._q_selection is not None and self._q_no_selection_on_press:
            self._q_no_selection_on_press = False
            self._q_selection.select(index, self.selectionCommand(index, event))
        self.setState(QAbstractItemView.NoState)
        if click:
            if event.button() == Qt.LeftButton:
                self.clicked.emit(index)
            if edited:
                return

    def mouseDoubleClickEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if not index.isValid() or not self._q_is_enabled(index) or self._q_pressed._index != index:
            self.mousePressEvent(event)
            return
        persistent = QPersistentModelIndex(index)
        self.doubleClicked.emit(persistent._index)
        if event.button() == Qt.LeftButton and not self.edit(persistent._index, QAbstractItemView.DoubleClicked,
                                                              event):
            self.activated.emit(persistent._index)
        self._q_pressed = QPersistentModelIndex()

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()
        new_current = QModelIndex()
        movement = {Qt.Key_Down: QAbstractItemView.MoveDown, Qt.Key_Up: QAbstractItemView.MoveUp,
                    Qt.Key_Left: QAbstractItemView.MoveLeft, Qt.Key_Right: QAbstractItemView.MoveRight,
                    Qt.Key_Home: QAbstractItemView.MoveHome, Qt.Key_End: QAbstractItemView.MoveEnd,
                    Qt.Key_PageUp: QAbstractItemView.MovePageUp, Qt.Key_PageDown: QAbstractItemView.MovePageDown}
        action = movement.get(key)
        if action is None and key == Qt.Key_Tab and self._q_tab_navigation:
            action = QAbstractItemView.MoveNext
        elif action is None and key == Qt.Key_Backtab and self._q_tab_navigation:
            action = QAbstractItemView.MovePrevious
        if action is not None:
            new_current = self.moveCursor(action, modifiers)
        old_current = self.currentIndex()
        selection = self._q_selection
        if new_current != old_current and new_current.isValid() and self._q_is_enabled(new_current) \
                and selection is not None:
            command = int(self.selectionCommand(new_current, event))
            hint = self.style().styleHint(QStyle.SH_ItemView_MovementWithoutUpdatingSelection, None, self)
            if command != _NO_UPDATE or hint:
                flags = QEnum(command, "", "SelectionFlag")
                if command & _CURRENT:
                    selection.setCurrentIndex(new_current, QItemSelectionModel.NoUpdate)
                    if not self._q_selection_start.isValid():
                        self._q_selection_start = QPersistentModelIndex(old_current)
                    rect = QRect(self.visualRect(self._q_selection_start._index).center(),
                                 self.visualRect(new_current).center())
                    self.setSelection(rect, flags)
                else:
                    selection.setCurrentIndex(new_current, flags)
                    self._q_selection_start = QPersistentModelIndex(new_current)
                    self.setSelection(QRect(self.visualRect(new_current).center(), QSize(1, 1)), flags)
                event.accept()
                return
        if key in (Qt.Key_Down, Qt.Key_Up, Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp,
                   Qt.Key_PageDown):
            event.accept()
        elif key in (Qt.Key_Enter, Qt.Key_Return):
            if self._q_state != int(QAbstractItemView.EditingState) or self.hasFocus():
                if self.currentIndex().isValid():
                    self.activated.emit(self.currentIndex())
                event.ignore()
        elif key in (Qt.Key_Space, Qt.Key_Select):
            current = self.currentIndex()
            if not self.edit(current, QAbstractItemView.AnyKeyPressed, event) and selection is not None:
                selection.select(current, self.selectionCommand(current, event))
            if key == Qt.Key_Space:
                self.keyboardSearch(event.text())
                event.accept()
        elif key == Qt.Key_F2:
            if not self.edit(self.currentIndex(), QAbstractItemView.EditKeyPressed, event):
                event.ignore()
        elif key == Qt.Key_A and int(modifiers) & int(Qt.ControlModifier):
            self.selectAll()
        else:
            modified = int(modifiers) & (int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.MetaModifier))
            if event.text() and not modified and not self.edit(self.currentIndex(),
                                                                QAbstractItemView.AnyKeyPressed, event):
                self.keyboardSearch(event.text())
                event.accept()
            else:
                event.ignore()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        index = self.currentIndex()
        if index.isValid():
            self.update(index)
        elif self._q_model.rowCount(self.rootIndex()) and self._q_selection is not None \
                and int(event.reason()) not in (int(Qt.MouseFocusReason), int(Qt.PopupFocusReason)):
            self._q_current_to_first()
        self.viewport().update()

    def _q_current_to_first(self):
        model = self._q_model
        root = self.rootIndex()
        for row in range(model.rowCount(root)):
            for column in range(model.columnCount(root)):
                index = model.index(row, column, root)
                if self._q_is_enabled(index) and not self.isIndexHidden(index):
                    self._q_selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
                    return

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        index = self.currentIndex()
        if index.isValid():
            self.update(index)
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.updateGeometries()

    def wheelEvent(self, event):
        super().wheelEvent(event)

    def event(self, event):
        return super().event(event)

    def inputMethodEvent(self, event):
        event.ignore()

    def selectedIndexesList(self):
        return self.selectedIndexes()

    def scheduleDelayedItemsLayout(self):
        self.doItemsLayout()

    def executeDelayedItemsLayout(self):
        self.doItemsLayout()

    def scrollToTop(self):
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())

    def scrollToBottom(self):
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def dirtyRegionOffset(self):
        return QPoint()

    def _q_visual_rect_of_selection(self, selection):
        rect = QRect()
        for index in selection.indexes() if hasattr(selection, "indexes") else selection:
            rect = rect.united(self.visualRect(index))
        return rect


# The header view

_NO_STATE, _RESIZE_SECTION, _MOVE_SECTION, _SELECT_SECTIONS = 0, 1, 2, 3
_H = int(Qt.Horizontal)


class QHeaderView(QAbstractItemView):
    sectionMoved = Signal(int, int, int)
    sectionResized = Signal(int, int, int)
    sectionPressed = Signal(int)
    sectionClicked = Signal(int)
    sectionEntered = Signal(int)
    sectionDoubleClicked = Signal(int)
    sectionCountChanged = Signal(int, int)
    sectionHandleDoubleClicked = Signal(int)
    sectionAutoResize = Signal(int, object)
    geometriesChanged = Signal()
    sortIndicatorChanged = Signal(int, object)

    # Defaults that let the base class run its overridable methods before this class has set its state.
    _q_count = 0
    _q_sizes = None
    _q_hidden_size = {}
    _q_v2l = None
    _q_l2v = None
    _q_pos = None
    _q_default_size = 100
    _q_min_size = -1
    _q_max_size = 1048575
    _q_offset = 0
    _q_stretch_last = False
    _q_modes = {}
    _q_mode = None
    _q_orientation = _H

    def __init__(self, orientation, parent=None):
        self._q_orientation = int(orientation)
        self._q_count = 0
        self._q_sizes = None
        self._q_hidden_size = {}
        self._q_v2l = None
        self._q_l2v = None
        self._q_pos = None
        self._q_default_size = 100 if self._q_orientation == _H else 30
        self._q_min_size = -1
        self._q_max_size = 1048575
        self._q_offset = 0
        self._q_stretch_last = False
        self._q_modes = {}
        self._q_mode = int(QHeaderView.Interactive)
        self._q_movable = False
        self._q_first_movable = True
        self._q_clickable = False
        self._q_highlight = False
        self._q_alignment = Qt.AlignCenter if int(orientation) == int(Qt.Horizontal) else Qt.AlignLeft | Qt.AlignVCenter
        self._q_sort_section = -1
        self._q_sort_order = Qt.AscendingOrder
        self._q_sort_shown = False
        self._q_cascading = False
        self._q_hstate = _NO_STATE
        self._q_press_section = -1
        self._q_section = -1
        self._q_target = -1
        self._q_first_pos = 0
        self._q_last_pos = 0
        self._q_hover_section = -1
        self._q_has_cursor = False
        self._q_resize_block = False
        self._q_hint_cache = None
        self._q_moving = False
        self._q_move_pos = 0
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setBackgroundRole(QPalette.Button)
        self.viewport().setMouseTracking(True)
        self.setMouseTracking(True)
        self._q_default_size = self.style().pixelMetric(
            QStyle.PM_HeaderDefaultSectionSizeHorizontal if self._q_orientation == _H
            else QStyle.PM_HeaderDefaultSectionSizeVertical, None, self)
        self.setSelectionMode(QAbstractItemView.NoSelection)

    def orientation(self):
        return Qt.Orientation(self._q_orientation)

    # Model

    def setModel(self, model):
        if model is None:
            model = _empty_model()
        if model is self._q_model:
            return
        super().setModel(model)
        self.initializeSections()

    def _q_model_slots(self):
        horizontal = self._q_orientation == _H
        inserted = "columnsInserted" if horizontal else "rowsInserted"
        removed = "columnsRemoved" if horizontal else "rowsRemoved"
        return (("headerDataChanged", self.headerDataChanged), (inserted, self.sectionsInserted),
                (removed, self.sectionsRemoved), ("modelReset", self._q_model_reset),
                ("layoutChanged", self._q_layout_changed), ("dataChanged", self._q_header_data_changed))

    def _q_header_data_changed(self, top_left, bottom_right, roles=None):
        if any(int(m) == int(QHeaderView.ResizeToContents) for m in self._q_all_modes()):
            self._q_resize_sections()

    def _q_layout_changed(self):
        self.initializeSections()
        self.viewport().update()

    def reset(self):
        super().reset()
        self.initializeSections()
        self._q_hint_cache = None

    def headerDataChanged(self, orientation, logical_first, logical_last):
        if int(orientation) != self._q_orientation:
            return
        self._q_hint_cache = None
        count = self.count()
        if logical_first < 0 or logical_last < 0 or logical_first >= count or logical_last >= count:
            self.initializeSections()
        else:
            for section in range(logical_first, logical_last + 1):
                self.updateSection(section)
            if any(int(m) == int(QHeaderView.ResizeToContents) for m in self._q_all_modes()):
                self._q_resize_sections()
        if self.isVisible():
            self.updateGeometries()
        self.viewport().update()

    def _q_model_count(self):
        model = self._q_model
        if model is None:
            return 0
        root = self.rootIndex()
        return model.columnCount(root) if self._q_orientation == _H else model.rowCount(root)

    def _q_all_modes(self):
        return [self._q_mode] + list(self._q_modes.values())

    # Section storage: `_q_sizes` is None while every section has the default size, none is hidden and the
    # visual order is the logical order. Then all positions are computed from the index.

    def _q_materialize(self):
        if self._q_sizes is None:
            self._q_sizes = [self._q_default_size] * self._q_count
            self._q_pos = None

    def _q_materialize_order(self):
        if self._q_v2l is None:
            self._q_v2l = list(range(self._q_count))
            self._q_l2v = list(range(self._q_count))

    def _q_positions(self):
        if self._q_pos is None:
            sizes = self._q_sizes
            order = self._q_v2l
            pos = [0] * (self._q_count + 1)
            total = 0
            if order is None:
                for i, size in enumerate(sizes):
                    pos[i] = total
                    total += size
            else:
                for i, logical in enumerate(order):
                    pos[i] = total
                    total += sizes[logical]
            pos[self._q_count] = total
            self._q_pos = pos
        return self._q_pos

    def count(self):
        return self._q_count

    def length(self):
        if self._q_sizes is None:
            return self._q_count * self._q_default_size
        return self._q_positions()[self._q_count]

    def offset(self):
        return self._q_offset

    def setOffset(self, offset):
        offset = int(offset)
        if offset == self._q_offset:
            return
        self._q_offset = offset
        self.viewport().update()

    def setOffsetToSectionPosition(self, visual_index):
        if 0 <= visual_index < self._q_count:
            self.setOffset(self._q_position_of_visual(visual_index))

    def setOffsetToLastSection(self):
        offset = self.length() - (self.viewport().width() if self._q_orientation == _H
                                  else self.viewport().height())
        self.setOffset(max(0, offset))

    def _q_set_scroll_offset(self, value, mode, maximum=0):
        """`maximum` is the end of the scroll bar that moved: there the last section ends at the edge of the view."""
        if int(mode) == int(QAbstractItemView.ScrollPerItem):
            if maximum > 0 and value == maximum:
                self.setOffsetToLastSection()
                return
            visible = self._q_visual_of_visible(value)
            self.setOffsetToSectionPosition(visible)
        else:
            self.setOffset(value)

    def _q_visual_of_visible(self, ordinal):
        """The visual index of the `ordinal`-th section that is not hidden."""
        if not self._q_hidden_size:
            return ordinal
        seen = -1
        for visual in range(self._q_count):
            if not self.isSectionHidden(self.logicalIndex(visual)):
                seen += 1
                if seen == ordinal:
                    return visual
        return self._q_count

    def logicalIndex(self, visual):
        if visual < 0 or visual >= self._q_count:
            return -1
        return visual if self._q_v2l is None else self._q_v2l[visual]

    def visualIndex(self, logical):
        if logical < 0 or logical >= self._q_count:
            return -1
        return logical if self._q_l2v is None else self._q_l2v[logical]

    def _q_position_of_visual(self, visual):
        if self._q_sizes is None:
            return visual * self._q_default_size
        return self._q_positions()[visual]

    def _q_size_of_visual(self, visual):
        if self._q_sizes is None:
            return self._q_default_size
        return self._q_sizes[self.logicalIndex(visual)]

    def sectionSize(self, logical):
        if logical < 0 or logical >= self._q_count:
            return 0
        if self._q_sizes is None:
            return self._q_default_size
        return self._q_sizes[logical]

    def sectionPosition(self, logical):
        visual = self.visualIndex(logical)
        if visual == -1:
            return -1
        return self._q_position_of_visual(visual)

    def sectionViewportPosition(self, logical):
        if logical < 0 or logical >= self._q_count:
            return -1
        if self.isSectionHidden(logical):
            return -1
        position = self.sectionPosition(logical) - self._q_offset
        if self._q_orientation == _H and self.isRightToLeft():
            return self.viewport().width() - position - self.sectionSize(logical)
        return position

    def visualIndexAt(self, position):
        count = self._q_count
        position += self._q_offset
        if count == 0 or position < 0 or position >= self.length():
            return -1
        if self._q_sizes is None:
            return position // self._q_default_size
        starts = self._q_positions()
        visual = bisect.bisect_right(starts, position, 0, count) - 1
        return visual if 0 <= visual < count else -1

    def logicalIndexAt(self, *args):
        if len(args) == 2:
            position = args[0] if self._q_orientation == _H else args[1]
        elif isinstance(args[0], QPoint):
            position = args[0].x() if self._q_orientation == _H else args[0].y()
        else:
            position = args[0]
        if self._q_orientation == _H and self.isRightToLeft():
            position = self.viewport().width() - position - 1
        return self.logicalIndex(self.visualIndexAt(position))

    def sectionsMoved(self):
        if self._q_v2l is None:
            return False
        return any(logical != visual for visual, logical in enumerate(self._q_v2l))

    def sectionsHidden(self):
        return bool(self._q_hidden_size)

    def hiddenSectionCount(self):
        return len(self._q_hidden_size)

    # Creating and removing sections

    def initializeSections(self, start=None, end=None):
        if start is not None:
            self._q_create_sections(start, end)
            return
        old = self._q_count
        new = self._q_model_count()
        if new <= 0:
            self._q_clear()
            if old != 0:
                self.sectionCountChanged.emit(old, 0)
        elif new != old:
            low = max(0, min(old, new - 1))
            self._q_create_sections(low, new - 1)

    def _q_clear(self):
        self._q_count = 0
        self._q_sizes = None
        self._q_hidden_size = {}
        self._q_v2l = None
        self._q_l2v = None
        self._q_pos = None
        self._q_hint_cache = None
        self.viewport().update()

    def _q_create_sections(self, start, end):
        old = self._q_count
        new = end + 1
        if new > old:
            if self._q_sizes is not None:
                self._q_sizes.extend([self._q_default_size] * (new - old))
            if self._q_v2l is not None:
                self._q_v2l.extend(range(old, new))
                self._q_l2v.extend(range(old, new))
        else:
            if self._q_sizes is not None:
                del self._q_sizes[new:]
            if self._q_v2l is not None:
                self._q_v2l = [logical for logical in self._q_v2l if logical < new]
                self._q_l2v = [0] * new
                for visual, logical in enumerate(self._q_v2l):
                    self._q_l2v[logical] = visual
            self._q_hidden_size = {k: v for k, v in self._q_hidden_size.items() if k < new}
        self._q_count = new
        self._q_pos = None
        self._q_hint_cache = None
        self._q_after_count_change(old, new)

    def _q_after_count_change(self, old, new):
        if self._q_stretch_last or self._q_has_auto_modes():
            self._q_resize_sections()
        self.sectionCountChanged.emit(old, new)
        self.viewport().update()

    def sectionsInserted(self, parent, first, last):
        if parent != self.rootIndex():
            return
        old = self._q_count
        count = last - first + 1
        self._q_hint_cache = None
        if first >= old and self._q_sizes is None and self._q_v2l is None:
            self._q_count = old + count
            self._q_pos = None
            self._q_after_count_change(old, self._q_count)
            return
        self._q_materialize()
        self._q_materialize_order()
        self._q_sizes[first:first] = [self._q_default_size] * count
        self._q_v2l = [logical + count if logical >= first else logical for logical in self._q_v2l]
        at = min(first, old)
        self._q_v2l[at:at] = range(first, first + count)
        self._q_l2v = [0] * (old + count)
        for visual, logical in enumerate(self._q_v2l):
            self._q_l2v[logical] = visual
        self._q_hidden_size = {(k + count if k >= first else k): v for k, v in self._q_hidden_size.items()}
        self._q_modes = {(k + count if k >= first else k): v for k, v in self._q_modes.items()}
        self._q_count = old + count
        self._q_pos = None
        self._q_after_count_change(old, self._q_count)

    def sectionsRemoved(self, parent, first, last):
        if parent != self.rootIndex():
            return
        old = self._q_count
        count = last - first + 1
        self._q_hint_cache = None
        if self._q_sizes is None and self._q_v2l is None:
            self._q_count = max(0, old - count)
            self._q_pos = None
            self._q_after_count_change(old, self._q_count)
            return
        if self._q_sizes is not None:
            del self._q_sizes[first:last + 1]
        if self._q_v2l is not None:
            self._q_v2l = [logical - count if logical > last else logical for logical in self._q_v2l
                           if not first <= logical <= last]
            self._q_l2v = [0] * (old - count)
            for visual, logical in enumerate(self._q_v2l):
                self._q_l2v[logical] = visual
        self._q_hidden_size = {(k - count if k > last else k): v for k, v in self._q_hidden_size.items()
                               if not first <= k <= last}
        self._q_modes = {(k - count if k > last else k): v for k, v in self._q_modes.items()
                         if not first <= k <= last}
        self._q_count = old - count
        self._q_pos = None
        self._q_after_count_change(old, self._q_count)

    # Sizes

    def defaultSectionSize(self):
        return self._q_default_size

    def setDefaultSectionSize(self, size):
        size = int(size)
        if size < 0:
            return
        old = self._q_default_size
        if size == old:
            return
        self._q_default_size = size
        if self._q_sizes is not None:
            for logical in range(self._q_count):
                if self._q_sizes[logical] == old and logical not in self._q_hidden_size:
                    self._q_sizes[logical] = size
            self._q_pos = None
        self._q_hint_cache = None
        if self._q_has_auto_modes() or self._q_stretch_last:
            self._q_resize_sections()
        self.viewport().update()
        self.updateGeometries()

    def resetDefaultSectionSize(self):
        self.setDefaultSectionSize(self.style().pixelMetric(
            QStyle.PM_HeaderDefaultSectionSizeHorizontal if self._q_orientation == _H
            else QStyle.PM_HeaderDefaultSectionSizeVertical, None, self))

    def minimumSectionSize(self):
        if self._q_min_size == -1:
            margin = 2 * self.style().pixelMetric(QStyle.PM_HeaderMargin, None, self)
            if self._q_orientation == _H:
                return self.fontMetrics().maxWidth() + margin
            return self.fontMetrics().height() + margin
        return self._q_min_size

    def setMinimumSectionSize(self, size):
        self._q_min_size = int(size)

    def maximumSectionSize(self):
        return self._q_max_size

    def setMaximumSectionSize(self, size):
        self._q_max_size = int(size) if size >= 0 else 1048575

    def resizeSection(self, logical, size):
        if logical < 0 or logical >= self._q_count:
            return
        size = int(size)
        if self.isSectionHidden(logical):
            self._q_hidden_size[logical] = size
            return
        old = self.sectionSize(logical)
        if old == size:
            return
        self._q_hint_cache = None
        self._q_materialize()
        self._q_sizes[logical] = size
        self._q_pos = None
        if not self.updatesEnabled():
            self.sectionResized.emit(logical, old, size)
            return
        if self._q_has_auto_modes() or (self._q_stretch_last and self.visualIndex(logical) < self._q_count - 1):
            self._q_resize_sections()
        self.viewport().update()
        self.sectionResized.emit(logical, old, size)

    def resizeSections(self, mode):
        self._q_resize_sections(int(mode), True)

    def _q_mode_of(self, logical):
        return self._q_modes.get(logical, self._q_mode)

    def setSectionResizeMode(self, *args):
        if len(args) == 1:
            self._q_mode = int(args[0])
            self._q_modes = {}
        else:
            logical, mode = args
            if logical < 0 or logical >= self._q_count:
                return
            self._q_modes[logical] = int(mode)
        self._q_resize_sections()

    def sectionResizeMode(self, logical):
        if logical < 0 or logical >= self._q_count:
            return QHeaderView.Fixed
        return QHeaderView.ResizeMode(self._q_mode_of(logical))

    def _q_has_auto_modes(self):
        auto = (int(QHeaderView.Stretch), int(QHeaderView.ResizeToContents))
        return self._q_mode in auto or any(m in auto for m in self._q_modes.values())

    def setStretchLastSection(self, stretch):
        self._q_stretch_last = bool(stretch)
        self._q_resize_sections()

    def stretchLastSection(self):
        return self._q_stretch_last

    def setCascadingSectionResizes(self, enable):
        self._q_cascading = bool(enable)

    def cascadingSectionResizes(self):
        return self._q_cascading

    def _q_view_section_hint(self, logical):
        view = self.parent()
        if not isinstance(view, QAbstractItemView):
            return 0
        return view.sizeHintForColumn(logical) if self._q_orientation == _H else view.sizeHintForRow(logical)

    def _q_resize_sections(self, global_mode=None, use_global=False):
        count = self._q_count
        if count == 0 or self._q_resize_block:
            return
        if not use_global and not self._q_stretch_last and not self._q_has_auto_modes():
            return
        self._q_resize_block = True
        try:
            last_visual = -1
            for visual in range(count - 1, -1, -1):
                if not self.isSectionHidden(self.logicalIndex(visual)):
                    last_visual = visual
                    break
            stretch_visual = last_visual if self._q_stretch_last and not use_global else -1
            extent = self.viewport().width() if self._q_orientation == _H else self.viewport().height()
            length = extent
            stretched = 0
            sizes = {}
            minimum = self.minimumSectionSize()
            for visual in range(count):
                logical = self.logicalIndex(visual)
                if self.isSectionHidden(logical):
                    continue
                if use_global and visual != stretch_visual:
                    mode = global_mode
                else:
                    mode = int(QHeaderView.Stretch) if visual == stretch_visual else self._q_mode_of(logical)
                if mode == int(QHeaderView.Stretch):
                    stretched += 1
                    continue
                if mode in (int(QHeaderView.Interactive), int(QHeaderView.Fixed)):
                    size = max(self.sectionSize(logical), minimum)
                else:
                    size = max(self._q_view_section_hint(logical), self.sectionSizeHint(logical))
                sizes[logical] = size
                length -= size
            stretch_size = -1
            remainder = 0
            if stretched > 0 and length > 0:
                stretch_size = max(length // stretched, minimum)
                remainder = length % stretched
            for visual in range(count):
                logical = self.logicalIndex(visual)
                if self.isSectionHidden(logical):
                    continue
                if logical in sizes:
                    new = sizes[logical]
                elif stretch_size != -1:
                    new = stretch_size
                    if remainder > 0:
                        new += 1
                        remainder -= 1
                else:
                    continue
                self._q_set_size_quiet(logical, new)
        finally:
            self._q_resize_block = False
        self.viewport().update()

    def _q_set_size_quiet(self, logical, size):
        old = self.sectionSize(logical)
        if old == size:
            return
        self._q_materialize()
        self._q_sizes[logical] = size
        self._q_pos = None
        self._q_hint_cache = None
        self.sectionResized.emit(logical, old, size)

    # Hiding and moving

    def isSectionHidden(self, logical):
        return logical in self._q_hidden_size

    def setSectionHidden(self, logical, hide):
        if logical < 0 or logical >= self._q_count:
            return
        if hide:
            if self.isSectionHidden(logical):
                return
            size = self.sectionSize(logical)
            old = size
            self._q_materialize()
            self._q_sizes[logical] = 0
            self._q_hidden_size[logical] = size
            self._q_pos = None
            self._q_hint_cache = None
            self.viewport().update()
            self.sectionResized.emit(logical, old, 0)
        else:
            if not self.isSectionHidden(logical):
                return
            size = self._q_hidden_size.pop(logical)
            if size <= 0:
                size = self._q_default_size
            self._q_materialize()
            self._q_sizes[logical] = 0
            self._q_pos = None
            self._q_hint_cache = None
            self.resizeSection(logical, size)
        if self._q_stretch_last or self._q_has_auto_modes():
            self._q_resize_sections()

    def hideSection(self, logical):
        self.setSectionHidden(logical, True)

    def showSection(self, logical):
        self.setSectionHidden(logical, False)

    def moveSection(self, from_visual, to_visual):
        if from_visual == to_visual:
            return
        count = self._q_count
        if from_visual < 0 or from_visual >= count or to_visual < 0 or to_visual >= count:
            return
        self._q_materialize()
        self._q_materialize_order()
        logical = self._q_v2l.pop(from_visual)
        self._q_v2l.insert(to_visual, logical)
        low, high = min(from_visual, to_visual), max(from_visual, to_visual)
        for visual in range(low, high + 1):
            self._q_l2v[self._q_v2l[visual]] = visual
        self._q_pos = None
        self._q_hint_cache = None
        self.viewport().update()
        self.sectionMoved.emit(logical, from_visual, to_visual)

    def swapSections(self, first, second):
        if first == second:
            return
        a, b = self.visualIndex(first), self.visualIndex(second)
        if a < 0 or b < 0:
            return
        self.moveSection(a, b)
        self.moveSection(b - 1 if a < b else b + 1, a)

    def setSectionsMovable(self, movable):
        self._q_movable = bool(movable)

    def sectionsMovable(self):
        return self._q_movable

    def isMovable(self):
        return self._q_movable

    def setFirstSectionMovable(self, movable):
        self._q_first_movable = bool(movable)

    def isFirstSectionMovable(self):
        return self._q_first_movable

    def setSectionsClickable(self, clickable):
        self._q_clickable = bool(clickable)

    def sectionsClickable(self):
        return self._q_clickable

    def isClickable(self):
        return self._q_clickable

    def setHighlightSections(self, highlight):
        self._q_highlight = bool(highlight)

    def highlightSections(self):
        return self._q_highlight

    def setDefaultAlignment(self, alignment):
        self._q_alignment = alignment

    def defaultAlignment(self):
        return self._q_alignment

    def setSortIndicator(self, logical, order):
        if logical < -1 or logical >= self._q_count:
            return
        if self._q_sort_section == logical and int(self._q_sort_order) == int(order):
            return
        old = self._q_sort_section
        self._q_sort_section = logical
        self._q_sort_order = order
        self.viewport().update()
        self.sortIndicatorChanged.emit(logical, order)

    def sortIndicatorSection(self):
        return self._q_sort_section

    def sortIndicatorOrder(self):
        return Qt.SortOrder(int(self._q_sort_order))

    def setSortIndicatorShown(self, show):
        self._q_sort_shown = bool(show)
        self._q_hint_cache = None
        self.viewport().update()

    def isSortIndicatorShown(self):
        return self._q_sort_shown

    # Size hints

    def initStyleOption(self, option, index=None):
        option.initFrom(self)
        option.state = QEnum(int(QStyle.State_Raised) | (int(QStyle.State_Horizontal) if self._q_orientation == _H
                                                         else 0) | (int(QStyle.State_Enabled)
                                                                    if self.isEnabled() else 0), "", "StateFlag")
        option.orientation = Qt.Orientation(self._q_orientation)
        option.section = 0

    def _q_header(self, logical, role):
        return self._q_model.headerData(logical, Qt.Orientation(self._q_orientation), role)

    def sectionSizeFromContents(self, logical):
        hint = self._q_header(logical, 13)
        if isinstance(hint, QSize):
            return QSize(hint)
        option = QStyleOptionHeader()
        self.initStyleOption(option)
        option.section = logical
        font = self._q_header(logical, _FONT)
        font = QFont(font) if isinstance(font, QFont) else self.font()
        font.setBold(True)
        option.fontMetrics = QFontMetrics(font)
        text = self._q_header(logical, _DISPLAY)
        option.text = "" if text is None else str(text)
        icon = self._q_header(logical, _DECORATION)
        option.icon = icon if isinstance(icon, QIcon) else (QIcon(icon) if isinstance(icon, QPixmap) else QIcon())
        if self._q_sort_shown:
            option.sortIndicator = QStyleOptionHeader.SortDown
        size = self.style().sizeFromContents(QStyle.CT_HeaderSection, option, QSize(), self)
        if self._q_sort_shown:
            margin = self.style().pixelMetric(QStyle.PM_HeaderMargin, option, self)
            if self._q_orientation == _H:
                size.setWidth(size.width() + size.height() + margin)
            else:
                size.setHeight(size.height() + size.width() + margin)
        return size

    def sectionSizeHint(self, logical):
        if logical < 0 or logical >= self._q_count:
            return -1
        if self.isSectionHidden(logical):
            return 0
        value = self._q_header(logical, 13)
        size = QSize(value) if isinstance(value, QSize) else self.sectionSizeFromContents(logical)
        hint = size.width() if self._q_orientation == _H else size.height()
        return max(self.minimumSectionSize(), min(hint, self.maximumSectionSize()))

    def sizeHint(self):
        if self._q_hint_cache is not None:
            return QSize(self._q_hint_cache)
        width = height = 0
        count = self._q_count
        if count and self._q_model is not None:
            for logical in list(range(min(count, 100))) + list(range(max(100, count - 100), count)):
                if self.isSectionHidden(logical):
                    continue
                hint = self.sectionSizeFromContents(logical)
                width, height = max(width, hint.width()), max(height, hint.height())
        self._q_hint_cache = QSize(width, height)
        return QSize(width, height)

    def viewportSizeHint(self):
        hint = self.sizeHint()
        if self._q_orientation == _H:
            return QSize(self.length(), hint.height())
        return QSize(hint.width(), self.length())
    def updateSection(self, logical):
        if self._q_orientation == _H:
            self.viewport().update(QRect(self.sectionViewportPosition(logical), 0, self.sectionSize(logical),
                                         self.viewport().height()))
        else:
            self.viewport().update(QRect(0, self.sectionViewportPosition(logical), self.viewport().width(),
                                         self.sectionSize(logical)))

    def updateGeometries(self):
        self.geometriesChanged.emit()

    def setVisible(self, visible):
        super().setVisible(visible)

    # Painting

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        horizontal = self._q_orientation == _H
        width, height = self.viewport().width(), self.viewport().height()
        count = self._q_count
        if count:
            rect = event.rect()
            start = self.visualIndexAt(rect.left() if horizontal else rect.top())
            end = self.visualIndexAt(rect.right() if horizontal else rect.bottom())
            start = 0 if start == -1 else start
            end = count - 1 if end == -1 else end
            start, end = min(start, end), max(start, end)
            selection = self._q_selection
            self._q_selected_cache = {}
            last_rect = None
            for visual in range(start, end + 1):
                logical = self.logicalIndex(visual)
                if self.isSectionHidden(logical):
                    continue
                position = self.sectionViewportPosition(logical)
                size = self.sectionSize(logical)
                section_rect = QRect(position, 0, size, height) if horizontal else QRect(0, position, width, size)
                painter.save()
                font = self._q_header(logical, _FONT)
                if isinstance(font, QFont):
                    painter.setFont(font)
                self.paintSection(painter, section_rect, logical)
                painter.restore()
                last_rect = section_rect
            tail = self.length() - self._q_offset
            limit = width if horizontal else height
            if tail < limit:
                option = QStyleOptionHeader()
                self.initStyleOption(option)
                if horizontal:
                    option.rect = QRect(tail, 0, limit - tail, height)
                else:
                    option.rect = QRect(0, tail, width, limit - tail)
                self.style().drawControl(QStyle.CE_HeaderEmptyArea, option, painter, self)
        else:
            option = QStyleOptionHeader()
            self.initStyleOption(option)
            option.rect = QRect(0, 0, width, height)
            self.style().drawControl(QStyle.CE_HeaderEmptyArea, option, painter, self)
        painter.end()

    def _q_section_selected(self, logical):
        selection = self._q_selection
        if selection is None or logical < 0 or logical >= self._q_count:
            return False
        cache = self.__dict__.setdefault("_q_selected_cache", {})
        value = cache.get(logical)
        if value is None:
            root = self.rootIndex()
            value = (selection.isColumnSelected(logical, root) if self._q_orientation == _H
                     else selection.isRowSelected(logical, root))
            cache[logical] = value
        return value

    def _q_section_intersects(self, logical):
        selection = self._q_selection
        if selection is None:
            return False
        root = self.rootIndex()
        return (selection.columnIntersectsSelection(logical, root) if self._q_orientation == _H
                else selection.rowIntersectsSelection(logical, root))

    def paintSection(self, painter, rect, logical):
        if not rect.isValid():
            return
        option = QStyleOptionHeader()
        self.initStyleOption(option)
        state = int(QStyle.State_None)
        if self.isEnabled():
            state |= int(QStyle.State_Enabled)
        if self._q_window().isActiveWindow():
            state |= int(QStyle.State_Active)
        if self._q_clickable:
            if logical == self._q_hover_section:
                state |= int(QStyle.State_MouseOver)
            if logical == self._q_press_section:
                state |= int(QStyle.State_Sunken)
            elif self._q_highlight:
                if self._q_section_intersects(logical):
                    state |= int(QStyle.State_On)
                if self._q_section_selected(logical):
                    state |= int(QStyle.State_Sunken)
        if state & (int(QStyle.State_On) | int(QStyle.State_Sunken)):
            bold = QFont(painter.font())
            bold.setBold(True)
            painter.setFont(bold)
        if self._q_sort_shown and self._q_sort_section == logical:
            option.sortIndicator = (QStyleOptionHeader.SortDown if int(self._q_sort_order) == int(Qt.AscendingOrder)
                                    else QStyleOptionHeader.SortUp)
        alignment = self._q_header(logical, _ALIGNMENT)
        option.rect = rect
        option.section = logical
        option.state = QEnum(int(option.state) | state, "", "StateFlag")
        option.textAlignment = (QEnum(int(alignment), "", "AlignmentFlag") if alignment is not None
                                else self._q_alignment)
        option.iconAlignment = Qt.AlignVCenter
        text = self._q_header(logical, _DISPLAY)
        option.text = "" if text is None else str(text)
        icon = self._q_header(logical, _DECORATION)
        option.icon = icon if isinstance(icon, QIcon) else (QIcon(icon) if isinstance(icon, QPixmap) else QIcon())
        brush = _brush_from(self._q_header(logical, _FOREGROUND))
        if brush is not None:
            option.palette.setBrush(QPalette.ButtonText, brush)
        old_origin = painter.brushOrigin()
        brush = _brush_from(self._q_header(logical, _BACKGROUND))
        if brush is not None:
            option.palette.setBrush(QPalette.Button, brush)
            option.palette.setBrush(QPalette.Window, brush)
            painter.setBrushOrigin(option.rect.topLeft())
        visual = self.visualIndex(logical)
        first = self._q_is_first_visible(visual)
        last = self._q_is_last_visible(visual)
        if first and last:
            option.position = QStyleOptionHeader.OnlyOneSection
        elif first:
            option.position = QStyleOptionHeader.Beginning
        elif last:
            option.position = QStyleOptionHeader.End
        else:
            option.position = QStyleOptionHeader.Middle
        option.orientation = Qt.Orientation(self._q_orientation)
        previous = self._q_section_selected(self.logicalIndex(visual - 1))
        following = self._q_section_selected(self.logicalIndex(visual + 1))
        if previous and following:
            option.selectedPosition = QStyleOptionHeader.NextAndPreviousAreSelected
        elif previous:
            option.selectedPosition = QStyleOptionHeader.PreviousIsSelected
        elif following:
            option.selectedPosition = QStyleOptionHeader.NextIsSelected
        else:
            option.selectedPosition = QStyleOptionHeader.NotAdjacent
        self.style().drawControl(QStyle.CE_Header, option, painter, self)
        painter.setBrushOrigin(old_origin)

    def _q_is_first_visible(self, visual):
        for v in range(visual):
            if not self.isSectionHidden(self.logicalIndex(v)):
                return False
        return True

    def _q_is_last_visible(self, visual):
        for v in range(self._q_count - 1, visual, -1):
            if not self.isSectionHidden(self.logicalIndex(v)):
                return False
        return True

    # Input

    def _q_pos_of(self, event):
        point = event.position().toPoint()
        return point.x() if self._q_orientation == _H else point.y()

    def _q_handle_at(self, position):
        visual = self.visualIndexAt(position)
        if visual == -1:
            return -1
        logical = self.logicalIndex(visual)
        start = self.sectionViewportPosition(logical)
        grip = self.style().pixelMetric(QStyle.PM_HeaderGripMargin, None, self)
        at_left = position < start + grip
        at_right = position > start + self.sectionSize(logical) - grip
        if self._q_orientation == _H and self.isRightToLeft():
            at_left, at_right = at_right, at_left
        if at_left:
            while visual > 0:
                visual -= 1
                other = self.logicalIndex(visual)
                if not self.isSectionHidden(other):
                    return other
        elif at_right:
            return logical
        return -1

    def mousePressEvent(self, event):
        if self._q_hstate != _NO_STATE or event.button() != Qt.LeftButton:
            return
        position = self._q_pos_of(event)
        handle = self._q_handle_at(position)
        if handle == -1:
            self._q_press_section = self.logicalIndexAt(position)
            if self._q_clickable:
                self.sectionPressed.emit(self._q_press_section)
            if self._q_movable:
                self._q_section = self._q_target = self._q_press_section
                if self._q_section == -1:
                    return
                if self._q_section == 0 and not self._q_first_movable:
                    pass
                else:
                    self._q_hstate = _MOVE_SECTION
                    self._q_moving = False
            elif self._q_clickable and self._q_press_section != -1:
                self.updateSection(self._q_press_section)
                self._q_hstate = _SELECT_SECTIONS
        elif self._q_mode_of(handle) == int(QHeaderView.Interactive):
            self._q_hstate = _RESIZE_SECTION
            self._q_section = handle
        self._q_first_pos = position
        self._q_last_pos = position

    def mouseMoveEvent(self, event):
        position = self._q_pos_of(event)
        if position < 0 and self._q_hstate != _SELECT_SECTIONS:
            return
        if int(event.buttons()) == 0:
            if self._q_hstate == _RESIZE_SECTION:
                self._q_hstate = _NO_STATE
                self._q_press_section = -1
            self._q_update_hover(self.logicalIndexAt(position))
            handle = self._q_handle_at(position)
            if handle != -1 and self._q_mode_of(handle) == int(QHeaderView.Interactive):
                if not self._q_has_cursor:
                    self.setCursor(Qt.SplitHCursor if self._q_orientation == _H else Qt.SplitVCursor)
                    self.viewport().setCursor(Qt.SplitHCursor if self._q_orientation == _H else Qt.SplitVCursor)
                    self._q_has_cursor = True
            elif self._q_has_cursor:
                self.unsetCursor()
                self.viewport().unsetCursor()
                self._q_has_cursor = False
            return
        if self._q_hstate == _RESIZE_SECTION:
            delta = position - self._q_last_pos
            size = max(self.sectionSize(self._q_section) + delta, self.minimumSectionSize())
            self.resizeSection(self._q_section, min(size, self.maximumSectionSize()))
            self._q_last_pos = position
        elif self._q_hstate == _MOVE_SECTION:
            if abs(position - self._q_first_pos) >= QApplication.startDragDistance() or self._q_moving:
                visual = self.visualIndexAt(position)
                if visual == -1:
                    return
                if visual == 0 and self.logicalIndex(0) == 0 and not self._q_first_movable:
                    return
                self._q_moving = True
                threshold = self._q_position_of_visual(visual) - self._q_offset + self._q_size_of_visual(visual) // 2
                moving = self.visualIndex(self._q_section)
                if visual < moving:
                    self._q_target = self.logicalIndex(visual if position < threshold else visual + 1)
                elif visual > moving:
                    self._q_target = self.logicalIndex(visual if position > threshold else visual - 1)
                else:
                    self._q_target = self._q_section
                self._q_move_pos = position
                self.viewport().update()
        elif self._q_hstate == _SELECT_SECTIONS:
            logical = self.logicalIndexAt(max(-self._q_offset, position))
            if logical == self._q_press_section:
                return
            if self._q_press_section != -1:
                self.updateSection(self._q_press_section)
            self._q_press_section = logical
            if self._q_clickable and logical != -1:
                self.sectionEntered.emit(logical)
                self.updateSection(logical)

    def _q_update_hover(self, logical):
        if logical == self._q_hover_section:
            return
        old = self._q_hover_section
        self._q_hover_section = logical
        if self._q_clickable:
            if old != -1:
                self.updateSection(old)
            if logical != -1:
                self.updateSection(logical)

    def mouseReleaseEvent(self, event):
        position = self._q_pos_of(event)
        state = self._q_hstate
        if state == _MOVE_SECTION and self._q_moving:
            from_visual = self.visualIndex(self._q_section)
            to_visual = self.visualIndex(self._q_target)
            self._q_moving = False
            self.moveSection(from_visual, to_visual)
            self._q_section = self._q_target = -1
        elif state in (_MOVE_SECTION, _SELECT_SECTIONS, _NO_STATE):
            if self._q_clickable:
                section = self.logicalIndexAt(position)
                if section != -1 and section == self._q_press_section:
                    self.sectionClicked.emit(section)
                if self._q_press_section != -1:
                    self.updateSection(self._q_press_section)
            elif state == _SELECT_SECTIONS:
                self.updateSection(self.logicalIndexAt(position))
        self._q_hstate = _NO_STATE
        self._q_press_section = -1
        self.viewport().update()

    def mouseDoubleClickEvent(self, event):
        position = self._q_pos_of(event)
        handle = self._q_handle_at(position)
        if handle > -1 and self._q_mode_of(handle) == int(QHeaderView.Interactive):
            self.sectionHandleDoubleClicked.emit(handle)
        else:
            self.sectionDoubleClicked.emit(self.logicalIndexAt(position))

    def viewportEvent(self, event):
        if event.type() == QEvent.Leave:
            self._q_update_hover(-1)
            if self._q_has_cursor and self._q_hstate == _NO_STATE:
                self.unsetCursor()
                self.viewport().unsetCursor()
                self._q_has_cursor = False
        return super().viewportEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._q_resize_sections()

    def _q_set_hover(self, index):
        pass

    # The views derived from QAbstractItemView answer these for the header: it has no items of its own

    def visualRect(self, index):
        return QRect()

    def scrollTo(self, index, hint=None):
        pass

    def indexAt(self, point):
        return QModelIndex()

    def moveCursor(self, action, modifiers):
        return QModelIndex()

    def horizontalOffset(self):
        return self._q_offset if self._q_orientation == _H else 0

    def verticalOffset(self):
        return self._q_offset if self._q_orientation != _H else 0

    def isIndexHidden(self, index):
        return True

    def setSelection(self, rect, flags):
        pass

    def visualRegionForSelection(self, selection):
        return QRegion()

    def mouseMoveTracking(self):
        return True

    def dataChanged(self, top_left, bottom_right, roles=None):
        pass

    def rowsInserted(self, parent, start, end):
        pass

    def rowsAboutToBeRemoved(self, parent, start, end):
        pass

    def _q_rows_removed_done(self, parent, first, last):
        pass

    def _q_rows_inserted(self, parent, first, last):
        pass

    def _q_rows_removed(self, parent, first, last):
        pass

    def _q_columns_inserted(self, parent, first, last):
        pass

    def _q_columns_removed(self, parent, first, last):
        pass

    def selectionChanged(self, selected, deselected):
        self._q_selected_cache = {}
        self.viewport().update()

    def currentChanged(self, current, previous):
        pass

    def keyPressEvent(self, event):
        event.ignore()

    def selectionCommand(self, index, event=None):
        return QEnum(_NO_UPDATE, "", "SelectionFlag")


class QTableCornerButton(QAbstractButton):
    def paintEvent(self, event):
        option = QStyleOptionHeader()
        option.initFrom(self)
        state = int(QStyle.State_None)
        if self.isEnabled():
            state |= int(QStyle.State_Enabled)
        if self.isActiveWindow():
            state |= int(QStyle.State_Active)
        if self.isDown():
            state |= int(QStyle.State_Sunken)
        option.state = QEnum(state, "", "StateFlag")
        option.rect = self.rect()
        option.position = QStyleOptionHeader.OnlyOneSection
        painter = QPainter(self)
        self.style().drawControl(QStyle.CE_Header, option, painter, self)
        painter.end()


# The table view

class QTableView(QAbstractItemView):
    _q_hheader = None
    _q_vheader = None
    _q_corner_button = None
    _q_geometry_block = False
    _q_show_grid = True
    _q_grid_style = Qt.SolidLine
    _q_word_wrap = True
    _q_visual_cursor = None
    _q_column_anchor = 0
    _q_row_anchor = 0

    def __init__(self, parent=None):
        self._q_visual_cursor = QPoint()
        super().__init__(parent)
        self._q_show_grid = True
        self._q_grid_style = Qt.SolidLine
        self._q_word_wrap = True
        self._q_sorting = False
        self._q_column_anchor = 0
        self._q_row_anchor = 0
        self.setTabKeyNavigation(True)
        self.setVerticalHeader(QHeaderView(Qt.Vertical, self))
        self.setHorizontalHeader(QHeaderView(Qt.Horizontal, self))
        for header in (self._q_hheader, self._q_vheader):
            header.setSectionsClickable(True)
            header.setHighlightSections(True)
        corner = QTableCornerButton(self)
        corner.setObjectName("qt_tableview_cornerbutton")
        corner.setFocusPolicy(Qt.NoFocus)
        corner.clicked.connect(self.selectAll)
        self._q_corner_button = corner
        self.updateGeometries()

    # Headers

    def setHorizontalHeader(self, header):
        if header is None or header is self._q_hheader:
            return
        old = self._q_hheader
        if old is not None:
            self._q_disconnect_header(old, True)
        if header.parent() is not self:
            header.setParent(self)
        self._q_hheader = header
        header.setModel(self._q_model)
        header.setSelectionModel(self._q_selection)
        header.sectionResized.connect(self._q_column_resized)
        header.sectionMoved.connect(self._q_column_moved)
        header.sectionCountChanged.connect(self._q_column_count_changed)
        header.sectionPressed.connect(self.selectColumn)
        header.sectionEntered.connect(self._q_select_column_entered)
        header.sectionHandleDoubleClicked.connect(self.resizeColumnToContents)
        header.geometriesChanged.connect(self.updateGeometries)
        header.setFocusPolicy(Qt.NoFocus)
        header.setVisible(old.isVisible() if old is not None and old.isHidden() is False else True)
        self.updateGeometries()

    def setVerticalHeader(self, header):
        if header is None or header is self._q_vheader:
            return
        old = self._q_vheader
        if old is not None:
            self._q_disconnect_header(old, False)
        if header.parent() is not self:
            header.setParent(self)
        self._q_vheader = header
        header.setModel(self._q_model)
        header.setSelectionModel(self._q_selection)
        header.sectionResized.connect(self._q_row_resized)
        header.sectionMoved.connect(self._q_row_moved)
        header.sectionCountChanged.connect(self._q_row_count_changed)
        header.sectionPressed.connect(self.selectRow)
        header.sectionEntered.connect(self._q_select_row_entered)
        header.sectionHandleDoubleClicked.connect(self.resizeRowToContents)
        header.geometriesChanged.connect(self.updateGeometries)
        header.setFocusPolicy(Qt.NoFocus)
        self.updateGeometries()

    def _q_disconnect_header(self, header, horizontal):
        if horizontal:
            header.sectionResized.disconnect(self._q_column_resized)
            header.sectionMoved.disconnect(self._q_column_moved)
            header.sectionCountChanged.disconnect(self._q_column_count_changed)
            header.sectionPressed.disconnect(self.selectColumn)
            header.sectionEntered.disconnect(self._q_select_column_entered)
            header.sectionHandleDoubleClicked.disconnect(self.resizeColumnToContents)
        else:
            header.sectionResized.disconnect(self._q_row_resized)
            header.sectionMoved.disconnect(self._q_row_moved)
            header.sectionCountChanged.disconnect(self._q_row_count_changed)
            header.sectionPressed.disconnect(self.selectRow)
            header.sectionEntered.disconnect(self._q_select_row_entered)
            header.sectionHandleDoubleClicked.disconnect(self.resizeRowToContents)
        header.geometriesChanged.disconnect(self.updateGeometries)
        header.hide()
        header.deleteLater()

    def horizontalHeader(self):
        return self._q_hheader

    def verticalHeader(self):
        return self._q_vheader

    def setModel(self, model):
        if model is None:
            model = _empty_model()
        if model is self._q_model:
            return
        if self._q_vheader is not None:
            self._q_vheader.setModel(model)
            self._q_hheader.setModel(model)
        super().setModel(model)

    def setSelectionModel(self, selection_model):
        if self._q_vheader is not None:
            self._q_vheader.setSelectionModel(selection_model)
            self._q_hheader.setSelectionModel(selection_model)
        super().setSelectionModel(selection_model)

    def setRootIndex(self, index):
        for header in (self._q_vheader, self._q_hheader):
            if header is not None:
                header.setRootIndex(index)
        super().setRootIndex(index)

    def reset(self):
        super().reset()
        self.updateGeometries()

    # Geometry of rows and columns

    def rowViewportPosition(self, row):
        return self._q_vheader.sectionViewportPosition(row)

    def rowAt(self, y):
        return self._q_vheader.logicalIndexAt(y)

    def rowHeight(self, row):
        return self._q_vheader.sectionSize(row)

    def setRowHeight(self, row, height):
        self._q_vheader.resizeSection(row, height)

    def columnViewportPosition(self, column):
        return self._q_hheader.sectionViewportPosition(column)

    def columnAt(self, x):
        return self._q_hheader.logicalIndexAt(x)

    def columnWidth(self, column):
        return self._q_hheader.sectionSize(column)

    def setColumnWidth(self, column, width):
        self._q_hheader.resizeSection(column, width)

    def isRowHidden(self, row):
        return self._q_vheader.isSectionHidden(row)

    def setRowHidden(self, row, hide):
        if 0 <= row < self._q_model.rowCount(self.rootIndex()):
            self._q_vheader.setSectionHidden(row, hide)

    def hideRow(self, row):
        self.setRowHidden(row, True)

    def showRow(self, row):
        self.setRowHidden(row, False)

    def isColumnHidden(self, column):
        return self._q_hheader.isSectionHidden(column)

    def setColumnHidden(self, column, hide):
        if 0 <= column < self._q_model.columnCount(self.rootIndex()):
            self._q_hheader.setSectionHidden(column, hide)

    def hideColumn(self, column):
        self.setColumnHidden(column, True)

    def showColumn(self, column):
        self.setColumnHidden(column, False)

    def showGrid(self):
        return self._q_show_grid

    def setShowGrid(self, show):
        if self._q_show_grid != bool(show):
            self._q_show_grid = bool(show)
            self.viewport().update()

    def gridStyle(self):
        return self._q_grid_style

    def setGridStyle(self, style):
        self._q_grid_style = style
        self.viewport().update()

    def wordWrap(self):
        return self._q_word_wrap

    def setWordWrap(self, on):
        self._q_word_wrap = bool(on)

    def isCornerButtonEnabled(self):
        return self._q_corner_button.isEnabled()

    def setCornerButtonEnabled(self, enable):
        self._q_corner_button.setEnabled(enable)

    def isSortingEnabled(self):
        return self._q_sorting

    def setSortingEnabled(self, enable):
        self._q_sorting = bool(enable)
        header = self._q_hheader
        header.setSortIndicatorShown(self._q_sorting)
        if self._q_sorting:
            header.sectionClicked.connect(self._q_sort_by_column)
            header.sortIndicatorChanged.connect(self.sortByColumn)
            self.sortByColumn(header.sortIndicatorSection(), header.sortIndicatorOrder())
        else:
            header.sectionClicked.disconnect(self._q_sort_by_column)
            header.sortIndicatorChanged.disconnect(self.sortByColumn)

    def _q_sort_by_column(self, column):
        header = self._q_hheader
        if header.sortIndicatorSection() == column:
            return
        header.setSortIndicator(column, Qt.AscendingOrder)

    def sortByColumn(self, column, order=None):
        if order is None:
            order = self._q_hheader.sortIndicatorOrder()
        if column < 0 or column >= self._q_hheader.count():
            return
        self._q_hheader.setSortIndicator(column, order)
        self._q_model.sort(column, order)

    # Index geometry

    def visualRect(self, index):
        if not self._q_is_index_valid(index) or index.parent() != self.rootIndex() or self.isIndexHidden(index):
            return QRect()
        row_position = self.rowViewportPosition(index.row())
        column_position = self.columnViewportPosition(index.column())
        grid = 1 if self._q_show_grid else 0
        return QRect(column_position, row_position, self.columnWidth(index.column()) - grid,
                     self.rowHeight(index.row()) - grid)

    def indexAt(self, point):
        row = self.rowAt(point.y())
        column = self.columnAt(point.x())
        if row >= 0 and column >= 0:
            return self._q_model.index(row, column, self.rootIndex())
        return QModelIndex()

    def horizontalOffset(self):
        return self._q_hheader.offset()

    def verticalOffset(self):
        return self._q_vheader.offset()

    def isIndexHidden(self, index):
        return self.isRowHidden(index.row()) or self.isColumnHidden(index.column())

    def sizeHintForRow(self, row):
        model = self._q_model
        root = self.rootIndex()
        if row < 0 or row >= model.rowCount(root):
            return -1
        left = max(0, self.columnAt(0))
        right = self.columnAt(self.viewport().width())
        if right == -1:
            right = model.columnCount(root) - 1
        option = self.viewOptions()
        hint = 0
        for visual in range(left, right + 1):
            logical = self._q_hheader.logicalIndex(visual)
            if self._q_hheader.isSectionHidden(logical):
                continue
            index = model.index(row, logical, root)
            editor = self._q_editor_of(index)
            if editor is not None and self._q_is_persistent(editor):
                hint = max(hint, editor.sizeHint().height())
            hint = max(hint, self.itemDelegate(index).sizeHint(option, index).height())
        return hint + 1 if self._q_show_grid else hint

    def sizeHintForColumn(self, column):
        model = self._q_model
        root = self.rootIndex()
        if column < 0 or column >= model.columnCount(root):
            return -1
        top = max(0, self.rowAt(0))
        bottom = self.rowAt(self.viewport().height())
        if bottom == -1:
            bottom = model.rowCount(root) - 1
        option = self.viewOptions()
        hint = 0
        for visual in range(top, bottom + 1):
            logical = self._q_vheader.logicalIndex(visual)
            if self._q_vheader.isSectionHidden(logical):
                continue
            index = model.index(logical, column, root)
            editor = self._q_editor_of(index)
            if editor is not None and self._q_is_persistent(editor):
                hint = max(hint, editor.sizeHint().width())
            hint = max(hint, self.itemDelegate(index).sizeHint(option, index).width())
        return hint + 1 if self._q_show_grid else hint

    def resizeRowToContents(self, row):
        content = self.sizeHintForRow(row)
        header = self._q_vheader.sectionSizeHint(row)
        self._q_vheader.resizeSection(row, max(content, header))

    def resizeRowsToContents(self):
        self._q_vheader.resizeSections(QHeaderView.ResizeToContents)

    def resizeColumnToContents(self, column):
        content = self.sizeHintForColumn(column)
        header = self._q_hheader.sectionSizeHint(column)
        self._q_hheader.resizeSection(column, max(content, header))

    def resizeColumnsToContents(self):
        self._q_hheader.resizeSections(QHeaderView.ResizeToContents)

    # Slots of the headers

    def _q_column_resized(self, column, old, new):
        self.updateGeometries()
        self.viewport().update()
        self.updateEditorGeometries()

    def _q_row_resized(self, row, old, new):
        self.updateGeometries()
        self.viewport().update()
        self.updateEditorGeometries()

    def _q_column_moved(self, column, old, new):
        self.updateGeometries()
        self.viewport().update()

    def _q_row_moved(self, row, old, new):
        self.updateGeometries()
        self.viewport().update()

    def _q_column_count_changed(self, old, new):
        self.updateGeometries()
        if self._q_h_mode == int(QAbstractItemView.ScrollPerItem):
            self._q_hheader._q_set_scroll_offset(self.horizontalScrollBar().value(), self._q_h_mode)
        else:
            self._q_hheader.setOffset(self.horizontalScrollBar().value())
        self.viewport().update()

    def _q_row_count_changed(self, old, new):
        self.updateGeometries()
        if self._q_v_mode == int(QAbstractItemView.ScrollPerItem):
            self._q_vheader._q_set_scroll_offset(self.verticalScrollBar().value(), self._q_v_mode)
        else:
            self._q_vheader.setOffset(self.verticalScrollBar().value())
        self.viewport().update()

    def _q_rows_inserted(self, parent, first, last):
        self.rowsInserted(parent, first, last)

    def _q_columns_inserted(self, parent, first, last):
        pass

    def _q_columns_removed(self, parent, first, last):
        pass

    def _q_rows_removed_done(self, parent, first, last):
        pass

    def rowCountChanged(self, old, new):
        self._q_row_count_changed(old, new)

    def columnCountChanged(self, old, new):
        self._q_column_count_changed(old, new)

    def rowResized(self, row, old, new):
        self._q_row_resized(row, old, new)

    def columnResized(self, column, old, new):
        self._q_column_resized(column, old, new)

    def rowMoved(self, row, old, new):
        self._q_row_moved(row, old, new)

    def columnMoved(self, column, old, new):
        self._q_column_moved(column, old, new)

    def rowsInserted(self, parent, start, end):
        self.updateGeometries()
        self.viewport().update()

    def verticalScrollbarAction(self, action):
        pass

    def horizontalScrollbarAction(self, action):
        pass

    def horizontalScrollbarValueChanged(self, value):
        pass

    def scrollContentsBy(self, dx, dy):
        self._q_delayed_auto_scroll_stop()
        if self.isRightToLeft():
            dx = -dx
        if dx:
            bar = self.horizontalScrollBar()
            self._q_hheader._q_set_scroll_offset(bar.value(), self._q_h_mode, bar.maximum())
        if dy:
            bar = self.verticalScrollBar()
            self._q_vheader._q_set_scroll_offset(bar.value(), self._q_v_mode, bar.maximum())
        self.viewport().update()
        self.updateEditorGeometries()

    def _q_delayed_auto_scroll_stop(self):
        pass

    def updateGeometries(self):
        if self._q_geometry_block or self._q_vheader is None or self._q_hheader is None:
            return
        self._q_geometry_block = True
        try:
            vheader, hheader = self._q_vheader, self._q_hheader
            width = 0
            if not vheader.isHidden():
                width = max(vheader.minimumWidth(), vheader.sizeHint().width())
                width = min(width, vheader.maximumWidth())
            height = 0
            if not hheader.isHidden():
                height = max(hheader.minimumHeight(), hheader.sizeHint().height())
                height = min(height, hheader.maximumHeight())
            reverse = self.isRightToLeft()
            if reverse:
                self.setViewportMargins(0, height, width, 0)
            else:
                self.setViewportMargins(width, height, 0, 0)
            geometry = self.viewport().geometry()
            vertical_left = geometry.right() + 1 if reverse else geometry.left() - width
            vheader.setGeometry(vertical_left, geometry.top(), width, geometry.height())
            if vheader.isHidden():
                vheader.updateGeometries()
            horizontal_top = geometry.top() - height
            hheader.setGeometry(geometry.left(), horizontal_top, geometry.width(), height)
            if hheader.isHidden():
                hheader.updateGeometries()
            corner = self._q_corner_button
            if corner is not None:
                if hheader.isHidden() or vheader.isHidden():
                    corner.setHidden(True)
                else:
                    corner.setHidden(False)
                    corner.setGeometry(vertical_left, horizontal_top, width, height)
            viewport_size = self.viewport().size()
            maximum = self.maximumViewportSize()
            horizontal_length = hheader.length()
            vertical_length = vheader.length()
            if maximum.width() >= horizontal_length and maximum.height() >= vertical_length:
                viewport_size = maximum
            self._q_update_bars(hheader, self.horizontalScrollBar(), viewport_size.width(), self._q_h_mode, True)
            self._q_update_bars(vheader, self.verticalScrollBar(), viewport_size.height(), self._q_v_mode, False)
            vheader._q_set_scroll_offset(self.verticalScrollBar().value(), self._q_v_mode,
                                         self.verticalScrollBar().maximum())
        finally:
            self._q_geometry_block = False
        super().updateGeometries()

    def _q_update_bars(self, header, bar, extent, mode, horizontal):
        count = header.count()
        in_view = 0
        total = 0
        for visual in range(count - 1, -1, -1):
            logical = header.logicalIndex(visual)
            if not header.isSectionHidden(logical):
                total += header.sectionSize(logical)
                if total > extent:
                    break
                in_view += 1
        in_view = max(in_view, 1)
        if mode == int(QAbstractItemView.ScrollPerItem):
            visible = count - header.hiddenSectionCount()
            bar.setRange(0, visible - in_view)
            bar.setPageStep(in_view)
            if in_view >= visible:
                header.setOffset(0)
            bar.setSingleStep(1)
        else:
            bar.setPageStep(extent)
            bar.setRange(0, header.length() - extent)
            bar.setSingleStep(max(extent // (in_view + 1), 2))

    def sizeHint(self):
        return super().sizeHint()

    # Scrolling and navigation

    def scrollTo(self, index, hint=None):
        if hint is None:
            hint = QAbstractItemView.EnsureVisible
        hint = int(hint)
        if not self._q_is_index_valid(index) or index.parent() != self.rootIndex() \
                or self.isRowHidden(index.row()) or self.isColumnHidden(index.column()):
            return
        size = self.viewport().size()
        hheader, vheader = self._q_hheader, self._q_vheader
        horizontal_offset = hheader.offset()
        vertical_offset = vheader.offset()
        position = hheader.sectionPosition(index.column())
        visual = hheader.visualIndex(index.column())
        cell_width = hheader.sectionSize(index.column())
        center = int(QAbstractItemView.PositionAtCenter)
        bar = self.horizontalScrollBar()
        if self._q_h_mode == int(QAbstractItemView.ScrollPerItem):
            at_left = position - horizontal_offset < 0
            at_right = position - horizontal_offset + cell_width > size.width()
            if hint == center or at_right:
                limit = size.width() // 2 if hint == center else size.width()
                x = cell_width
                while visual > 0:
                    x += self.columnWidth(hheader.logicalIndex(visual - 1))
                    if x > limit:
                        break
                    visual -= 1
            if at_right or hint == center or at_left:
                hidden = 0
                if hheader.sectionsHidden():
                    for s in range(visual - 1, -1, -1):
                        if hheader.isSectionHidden(hheader.logicalIndex(s)):
                            hidden += 1
                bar.setValue(visual - hidden)
        elif hint == center:
            bar.setValue(position - (size.width() - cell_width) // 2)
        elif position - horizontal_offset < 0 or cell_width > size.width():
            bar.setValue(position)
        elif position - horizontal_offset + cell_width > size.width():
            bar.setValue(position - size.width() + cell_width)
        vbar = self.verticalScrollBar()
        vposition = vheader.sectionPosition(index.row())
        vvisual = vheader.visualIndex(index.row())
        cell_height = vheader.sectionSize(index.row())
        per_pixel = self._q_v_mode == int(QAbstractItemView.ScrollPerPixel)
        if vposition - vertical_offset < 0 or cell_height > size.height() \
                or hint == int(QAbstractItemView.PositionAtTop):
            vbar.setValue(vposition if per_pixel else vvisual)
        elif vposition - vertical_offset + cell_height > size.height() \
                or hint == int(QAbstractItemView.PositionAtBottom):
            if per_pixel:
                vbar.setValue(vbar.value() + vposition - vertical_offset - size.height() + cell_height)
            else:
                y = cell_height
                while vvisual > 0:
                    y += self.rowHeight(vheader.logicalIndex(vvisual - 1))
                    if y > size.height():
                        break
                    vvisual -= 1
                vbar.setValue(vvisual)
        elif hint == center:
            if per_pixel:
                vbar.setValue(vposition - (size.height() - cell_height) // 2)
            else:
                y = cell_height
                while vvisual > 0:
                    y += self.rowHeight(vheader.logicalIndex(vvisual - 1))
                    if y > size.height() // 2 + cell_height // 2:
                        break
                    vvisual -= 1
                vbar.setValue(vvisual)
        self.update(index)

    def _q_next_active(self, header, start, step, limit):
        """The visual index from `start` in direction `step` whose section is shown, or None."""
        visual = start
        while 0 <= visual <= limit:
            if not header.isSectionHidden(header.logicalIndex(visual)):
                return visual
            visual += step
        return None

    def moveCursor(self, action, modifiers):
        model = self._q_model
        root = self.rootIndex()
        vheader, hheader = self._q_vheader, self._q_hheader
        bottom = model.rowCount(root) - 1
        while bottom >= 0 and vheader.isSectionHidden(vheader.logicalIndex(bottom)):
            bottom -= 1
        right = model.columnCount(root) - 1
        while right >= 0 and hheader.isSectionHidden(hheader.logicalIndex(right)):
            right -= 1
        if bottom == -1 or right == -1:
            return QModelIndex()
        current = self.currentIndex()
        if not current.isValid():
            row = 0
            column = 0
            while column < right and hheader.isSectionHidden(hheader.logicalIndex(column)):
                column += 1
            while row < bottom and vheader.isSectionHidden(vheader.logicalIndex(row)):
                row += 1
            self._q_visual_cursor = QPoint(column, row)
            return model.index(vheader.logicalIndex(row), hheader.logicalIndex(column), root)
        visual_current = QPoint(hheader.visualIndex(current.column()), vheader.visualIndex(current.row()))
        if visual_current != self._q_visual_cursor:
            self._q_visual_cursor = visual_current
        visual_row = min(self._q_visual_cursor.y(), bottom)
        visual_column = min(self._q_visual_cursor.x(), right)
        first_row = self._q_next_active(vheader, 0, 1, bottom)
        first_column = self._q_next_active(hheader, 0, 1, right)
        if self.isRightToLeft():
            if action == QAbstractItemView.MoveLeft:
                action = QAbstractItemView.MoveRight
            elif action == QAbstractItemView.MoveRight:
                action = QAbstractItemView.MoveLeft
        action = int(action)
        control = int(modifiers) & int(Qt.ControlModifier)
        if action == int(QAbstractItemView.MoveUp):
            found = self._q_next_active(vheader, visual_row - 1, -1, bottom)
            visual_row = found if found is not None else visual_row
        elif action == int(QAbstractItemView.MoveDown):
            found = self._q_next_active(vheader, visual_row + 1, 1, bottom)
            visual_row = found if found is not None else visual_row
        elif action in (int(QAbstractItemView.MoveLeft), int(QAbstractItemView.MovePrevious)):
            found = self._q_next_active(hheader, visual_column - 1, -1, right)
            if found is not None:
                visual_column = found
            elif action == int(QAbstractItemView.MovePrevious):
                prev_row = self._q_next_active(vheader, visual_row - 1, -1, bottom)
                visual_row = prev_row if prev_row is not None else self._q_last_active(vheader, bottom)
                visual_column = self._q_last_active(hheader, right)
        elif action in (int(QAbstractItemView.MoveRight), int(QAbstractItemView.MoveNext)):
            found = self._q_next_active(hheader, visual_column + 1, 1, right)
            if found is not None:
                visual_column = found
            elif action == int(QAbstractItemView.MoveNext):
                next_row = self._q_next_active(vheader, visual_row + 1, 1, bottom)
                visual_row = next_row if next_row is not None else first_row
                visual_column = first_column
        elif action == int(QAbstractItemView.MoveHome):
            visual_column = first_column
            if control:
                visual_row = first_row
        elif action == int(QAbstractItemView.MoveEnd):
            visual_column = self._q_last_active(hheader, right)
            if control:
                visual_row = self._q_last_active(vheader, bottom)
        elif action == int(QAbstractItemView.MovePageUp):
            new_row = self.rowAt(self.visualRect(current).bottom() - self.viewport().height())
            if new_row == -1:
                new_row = vheader.logicalIndex(first_row)
            return model.index(new_row, current.column(), root)
        elif action == int(QAbstractItemView.MovePageDown):
            new_row = self.rowAt(self.visualRect(current).top() + self.viewport().height())
            if new_row == -1:
                new_row = vheader.logicalIndex(self._q_last_active(vheader, bottom))
            return model.index(new_row, current.column(), root)
        self._q_visual_cursor = QPoint(visual_column, visual_row)
        row = vheader.logicalIndex(visual_row)
        column = hheader.logicalIndex(visual_column)
        if not model.hasIndex(row, column, root):
            return QModelIndex()
        result = model.index(row, column, root)
        if not self.isRowHidden(row) and not self.isColumnHidden(column) and self._q_is_enabled(result):
            return result
        return QModelIndex()

    def _q_last_active(self, header, limit):
        found = self._q_next_active(header, limit, -1, limit)
        return found if found is not None else limit

    def setSelection(self, rect, command):
        left, right = min(rect.left(), rect.right()), max(rect.left(), rect.right())
        top, bottom = min(rect.top(), rect.bottom()), max(rect.top(), rect.bottom())
        if self.isRightToLeft():
            left, right = right, left
        tl = self.indexAt(QPoint(left, top))
        br = self.indexAt(QPoint(right, bottom))
        selection = self._q_selection
        if selection is None or not tl.isValid() or not br.isValid() or not self._q_is_enabled(tl) \
                or not self._q_is_enabled(br):
            return
        vheader, hheader = self._q_vheader, self._q_hheader
        vertical_moved, horizontal_moved = vheader.sectionsMoved(), hheader.sectionsMoved()
        ranges = QItemSelection()
        if not vertical_moved and not horizontal_moved:
            ranges.append(self._q_range(tl, br))
        else:
            top_v, bottom_v = sorted((vheader.visualIndex(tl.row()), vheader.visualIndex(br.row())))
            left_v, right_v = sorted((hheader.visualIndex(tl.column()), hheader.visualIndex(br.column())))
            rows = [vheader.logicalIndex(v) for v in range(top_v, bottom_v + 1)]
            for visual in range(left_v, right_v + 1):
                column = hheader.logicalIndex(visual)
                start = prev = rows[0]
                for row in rows[1:] + [None]:
                    if row is not None and row == prev + 1:
                        prev = row
                        continue
                    root = self.rootIndex()
                    ranges.append(self._q_range(self._q_model.index(start, column, root),
                                                self._q_model.index(prev, column, root)))
                    if row is not None:
                        start = prev = row
        selection.select(ranges, command)

    @staticmethod
    def _q_range(top_left, bottom_right):
        from ._core import QItemSelectionRange
        return QItemSelectionRange(top_left, bottom_right)

    def visualRegionForSelection(self, selection):
        from ._paint import QRegion
        region = QRegion()
        if not len(selection):
            return region
        viewport_rect = self.viewport().rect()
        grid = 1 if self._q_show_grid else 0
        vheader, hheader = self._q_vheader, self._q_hheader
        vertical_moved, horizontal_moved = vheader.sectionsMoved(), hheader.sectionsMoved()
        root = self.rootIndex()
        for rng in selection:
            if rng.parent() != root or not rng.isValid():
                continue
            if vertical_moved or horizontal_moved:
                for row in range(rng.top(), rng.bottom() + 1):
                    for column in range(rng.left(), rng.right() + 1):
                        cell = self.visualRect(self._q_model.index(row, column, root))
                        if cell.isValid() and viewport_rect.intersects(cell):
                            region = region.united(QRegion(cell))
                continue
            row_top = self.rowViewportPosition(rng.top())
            row_bottom = self.rowViewportPosition(rng.bottom()) + self.rowHeight(rng.bottom())
            col_left = self.columnViewportPosition(rng.left())
            col_right = self.columnViewportPosition(rng.right()) + self.columnWidth(rng.right())
            area = QRect(QPoint(col_left, row_top), QPoint(col_right - 1 - grid, row_bottom - 1 - grid))
            if viewport_rect.intersects(area):
                region = region.united(QRegion(area))
        return region

    def selectRow(self, row):
        self._q_select_row(row, True)

    def selectColumn(self, column):
        self._q_select_column(column, True)

    def _q_select_row_entered(self, row):
        self._q_select_row(row, False)

    def _q_select_column_entered(self, column):
        self._q_select_column(column, False)

    def _q_select_row(self, row, anchor):
        if self._q_behavior == int(QAbstractItemView.SelectColumns) or (
                self._q_selection_mode == int(QAbstractItemView.SingleSelection)
                and self._q_behavior == int(QAbstractItemView.SelectItems)):
            return
        model, root = self._q_model, self.rootIndex()
        if not 0 <= row < model.rowCount(root):
            return
        column = self._q_hheader.logicalIndexAt(0)
        index = model.index(row, column, root)
        command = int(self.selectionCommand(index, None))
        self._q_selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
        if (anchor and not command & _CURRENT) or self._q_selection_mode == int(QAbstractItemView.SingleSelection):
            self._q_row_anchor = row
        if self._q_selection_mode != int(QAbstractItemView.SingleSelection) and command & _TOGGLE:
            if anchor:
                selected = index in self._q_selection.selectedRows()
                self._q_ctrl_drag_flag = _DESELECT if selected else _SELECT
            command &= ~_TOGGLE
            command |= self._q_ctrl_drag_flag
            if not anchor:
                command |= _CURRENT
        low, high = sorted((self._q_row_anchor, row))
        columns = model.columnCount(root)
        ranges = QItemSelection()
        if self._q_vheader.sectionsMoved() and self._q_row_anchor != row or command & _CURRENT:
            first, last = sorted((self._q_vheader.visualIndex(self._q_row_anchor), self._q_vheader.visualIndex(row)))
            for visual in range(first, last + 1):
                logical = self._q_vheader.logicalIndex(visual)
                if not self.isRowHidden(logical):
                    ranges.append(self._q_range(model.index(logical, 0, root), model.index(logical, columns - 1, root)))
        else:
            ranges.append(self._q_range(model.index(low, 0, root), model.index(high, columns - 1, root)))
        self._q_selection.select(ranges, QEnum(command | _ROWS, "", "SelectionFlag"))

    def _q_select_column(self, column, anchor):
        if self._q_behavior == int(QAbstractItemView.SelectRows) or (
                self._q_selection_mode == int(QAbstractItemView.SingleSelection)
                and self._q_behavior == int(QAbstractItemView.SelectItems)):
            return
        model, root = self._q_model, self.rootIndex()
        if not 0 <= column < model.columnCount(root):
            return
        row = self._q_vheader.logicalIndexAt(0)
        index = model.index(row, column, root)
        command = int(self.selectionCommand(index, None))
        self._q_selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
        if (anchor and not command & _CURRENT) or self._q_selection_mode == int(QAbstractItemView.SingleSelection):
            self._q_column_anchor = column
        if self._q_selection_mode != int(QAbstractItemView.SingleSelection) and command & _TOGGLE:
            if anchor:
                selected = index in self._q_selection.selectedColumns()
                self._q_ctrl_drag_flag = _DESELECT if selected else _SELECT
            command &= ~_TOGGLE
            command |= self._q_ctrl_drag_flag
            if not anchor:
                command |= _CURRENT
        low, high = sorted((self._q_column_anchor, column))
        rows = model.rowCount(root)
        ranges = QItemSelection()
        if self._q_hheader.sectionsMoved() and self._q_column_anchor != column or command & _CURRENT:
            first, last = sorted((self._q_hheader.visualIndex(self._q_column_anchor),
                                  self._q_hheader.visualIndex(column)))
            for visual in range(first, last + 1):
                logical = self._q_hheader.logicalIndex(visual)
                if not self.isColumnHidden(logical):
                    ranges.append(self._q_range(model.index(0, logical, root), model.index(rows - 1, logical, root)))
        else:
            ranges.append(self._q_range(model.index(0, low, root), model.index(rows - 1, high, root)))
        self._q_selection.select(ranges, QEnum(command | _COLUMNS, "", "SelectionFlag"))

    # Painting

    def paintEvent(self, event):
        viewport = self.viewport()
        painter = QPainter(viewport)
        model, root = self._q_model, self.rootIndex()
        hheader, vheader = self._q_hheader, self._q_vheader
        palette = self._q_view_palette()
        painter.fillRect(viewport.rect(), palette.brush(QPalette.Base))
        if hheader.count() == 0 or vheader.count() == 0:
            painter.end()
            return
        option = self.viewOptions()
        grid = 1 if self._q_show_grid else 0
        dirty = event.rect()
        first_row = max(vheader.visualIndexAt(dirty.top()), 0)
        last_row = vheader.visualIndexAt(dirty.bottom())
        if last_row == -1:
            last_row = vheader.count() - 1
        first_col = max(hheader.visualIndexAt(dirty.left()), 0)
        last_col = hheader.visualIndexAt(dirty.right())
        if last_col == -1:
            last_col = hheader.count() - 1
        alternate = self._q_alternating
        selection = self._q_selection
        current = self.currentIndex()
        focused = self.hasFocus() or viewport.hasFocus()
        hover = self._q_hover._index
        enabled = bool(int(option.state) & int(QStyle.State_Enabled))
        base_state = int(option.state)
        for visual_row in range(first_row, last_row + 1):
            row = vheader.logicalIndex(visual_row)
            if vheader.isSectionHidden(row):
                continue
            row_y = vheader.sectionViewportPosition(row)
            row_h = vheader.sectionSize(row) - grid
            if alternate and visual_row & 1:
                option.features = QEnum(int(option.features) | int(QStyleOptionViewItem.Alternate), "",
                                        "ViewItemFeature")
            else:
                option.features = QEnum(int(option.features) & ~int(QStyleOptionViewItem.Alternate), "",
                                        "ViewItemFeature")
            for visual_col in range(first_col, last_col + 1):
                column = hheader.logicalIndex(visual_col)
                if hheader.isSectionHidden(column):
                    continue
                col_x = hheader.sectionViewportPosition(column)
                col_w = hheader.sectionSize(column) - grid
                index = model.index(row, column, root)
                if not index.isValid():
                    continue
                option.rect = QRect(col_x, row_y, col_w, row_h)
                if not option.rect.intersects(dirty):
                    continue
                self._q_draw_cell(painter, option, index, selection, current, focused, hover, enabled, base_state)
        if self._q_show_grid:
            color = self._q_grid_color(option)
            painter.save()
            pen = QPen(color, 0, self._q_grid_style)
            painter.setPen(pen)
            # The grid ends with the last row and the last column.
            right = min(dirty.right(), hheader.length() - hheader.offset() - 1)
            bottom = min(dirty.bottom(), vheader.length() - vheader.offset() - 1)
            for visual_col in range(first_col, last_col + 1):
                column = hheader.logicalIndex(visual_col)
                if hheader.isSectionHidden(column):
                    continue
                x = hheader.sectionViewportPosition(column) + hheader.sectionSize(column) - 1
                painter.drawLine(x, dirty.top(), x, bottom)
            for visual_row in range(first_row, last_row + 1):
                row = vheader.logicalIndex(visual_row)
                if vheader.isSectionHidden(row):
                    continue
                y = vheader.sectionViewportPosition(row) + vheader.sectionSize(row) - 1
                painter.drawLine(dirty.left(), y, right, y)
            painter.restore()
        painter.end()

    def _q_grid_color(self, option):
        rule = self._base_style()
        color = rule.color("gridline-color") if not rule.is_empty() else None
        if color is not None:
            return color
        return QColor.fromRgba(self.style().styleHint(QStyle.SH_Table_GridLineColor, option, self))

    def _q_draw_cell(self, painter, option, index, selection, current, focused, hover, enabled, base_state):
        opt = QStyleOptionViewItem(option)
        state = base_state
        if selection is not None and selection.isSelected(index):
            state |= int(QStyle.State_Selected)
        if index == hover:
            state |= int(QStyle.State_MouseOver)
        if enabled and not int(self._q_model.flags(index)) & _ITEM_ENABLED:
            state &= ~int(QStyle.State_Enabled)
        if index == current and focused and current.isValid():
            state |= int(QStyle.State_HasFocus)
        opt.state = QEnum(state, "", "StateFlag")
        self.style().drawPrimitive(QStyle.PE_PanelItemViewRow, opt, painter, self)
        self.itemDelegate(index).paint(painter, opt, index)

    def timerEvent(self, event):
        pass

__all__ = ["QAbstractItemDelegate", "QStyledItemDelegate", "QAbstractItemView", "QHeaderView", "QTableView",
           "QTableCornerButton"]
