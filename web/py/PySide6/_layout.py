"""Qt's layout engine: the space distribution of box and grid layouts, and the layout items around it."""

from ._base import Qt, QEnum, QtBase
from ._core import QObject, Signal, note_unimplemented
from ._geom import QMargins, QRect, QSize
from ._widget import GUI, QSizePolicy, QWidget, QWIDGETSIZE_MAX

QLAYOUTSIZE_MAX = 524287

_H = int(Qt.Horizontal)
_V = int(Qt.Vertical)
_HMASK = int(Qt.AlignHorizontal_Mask)
_VMASK = int(Qt.AlignVertical_Mask)
_LEFT = int(Qt.AlignLeft)
_RIGHT = int(Qt.AlignRight)
_TOP = int(Qt.AlignTop)
_BOTTOM = int(Qt.AlignBottom)
_GROW, _EXPAND, _SHRINK = 1, 2, 4
_IGNORED = 13

WINDOW_MARGIN = 11
CHILD_MARGIN = 9
DEFAULT_SPACING = 6


class _Cell:
    """One row or column of a layout during the space distribution."""

    __slots__ = ("stretch", "hint", "maximum", "minimum", "expansive", "empty", "spacing", "done", "pos", "size")

    def __init__(self, stretch=0, minimum=0):
        self.stretch = stretch
        self.minimum = self.hint = minimum
        self.maximum = QLAYOUTSIZE_MAX
        self.expansive = False
        self.empty = True
        self.spacing = 0
        self.done = False
        self.pos = 0
        self.size = 0

    def copy(self):
        other = _Cell.__new__(_Cell)
        for name in _Cell.__slots__:
            setattr(other, name, getattr(self, name))
        return other

    def smart_hint(self):
        return self.minimum if self.stretch > 0 else self.hint


def _div(a, b):
    """Integer division that rounds towards zero, as C++ does."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def _fround(value):
    q = _div(value, 256)
    return q if value - q * 256 < 128 else q + 1


def geom_calc(chain, start, count, pos, space, spacer=-1):
    """Give `space` to `count` cells of `chain` from `start`. Sets pos and size of each."""
    hint_sum = min_sum = stretch_sum = spacing_sum = 0
    expanding = 0
    all_empty_nonstretch = True
    pending = -1
    spacers = 0
    cells = chain[start:start + count]
    for cell in cells:
        cell.done = False
        hint_sum += cell.minimum if cell.stretch > 0 else cell.hint
        min_sum += cell.minimum
        stretch_sum += cell.stretch
        if not cell.empty:
            if pending >= 0:
                spacing_sum += pending
                spacers += 1
            pending = spacer if spacer >= 0 else cell.spacing
        if cell.expansive:
            expanding += 1
        all_empty_nonstretch = all_empty_nonstretch and cell.empty and not cell.expansive and cell.stretch <= 0

    extra_space = 0
    if space < min_sum + spacing_sum:
        min_total = min_sum + spacing_sum
        if spacer >= 0:
            spacer = _div(spacer * space, min_total) if min_total > 0 else 0
            spacing_sum = spacer * spacers
        minimums = sorted(cell.minimum for cell in cells)
        space_left = space - spacing_sum
        total = index = used = current = 0
        while index < count and used < space_left:
            current = minimums[index]
            used = total + current * (count - index)
            total += current
            index += 1
        index -= 1
        deficit = used - space_left
        items = count - index
        per_item = _div(deficit, items)
        remainder = deficit - per_item * items
        largest = current - per_item
        rest = 0
        for cell in cells:
            limit = largest
            rest += remainder
            if rest >= items:
                limit -= 1
                rest -= items
            cell.size = min(cell.minimum, limit)
            cell.done = True
    elif space < hint_sum + spacing_sum:
        n = count
        space_left = space - spacing_sum
        overdraft = hint_sum - space_left
        for cell in cells:
            hint = cell.smart_hint()
            if not cell.done and cell.minimum >= hint:
                cell.size = hint
                cell.done = True
                space_left -= hint
                n -= 1
        finished = n == 0
        while not finished:
            finished = True
            over = overdraft * 256
            carry = 0
            for cell in cells:
                if cell.done:
                    continue
                carry += _div(over, n)
                w = _fround(carry)
                cell.size = cell.smart_hint() - w
                carry -= w * 256
                if cell.size < cell.minimum:
                    cell.done = True
                    cell.size = cell.minimum
                    finished = False
                    overdraft -= cell.smart_hint() - cell.minimum
                    n -= 1
                    break
    else:
        n = count
        space_left = space - spacing_sum
        for cell in cells:
            hint = cell.smart_hint()
            if not cell.done and (cell.maximum <= hint or (
                    not all_empty_nonstretch and cell.empty and not cell.expansive and cell.stretch == 0)):
                cell.size = hint
                cell.done = True
                space_left -= hint
                stretch_sum -= cell.stretch
                if cell.expansive:
                    expanding -= 1
                n -= 1
        extra_space = space_left
        while True:
            surplus = deficit = 0
            fixed_space = space_left * 256
            carry = 0
            for cell in cells:
                if cell.done:
                    continue
                extra_space = 0
                if stretch_sum > 0:
                    carry += _div(fixed_space * cell.stretch, stretch_sum)
                elif expanding > 0:
                    carry += _div(fixed_space * (1 if cell.expansive else 0), expanding)
                else:
                    carry += _div(fixed_space, n)
                w = _fround(carry)
                cell.size = w
                carry -= w * 256
                hint = cell.smart_hint()
                if w < hint:
                    deficit += hint - w
                elif w > cell.maximum:
                    surplus += w - cell.maximum
            if deficit > 0 and surplus <= deficit:
                for cell in cells:
                    hint = cell.smart_hint()
                    if not cell.done and cell.size < hint:
                        cell.size = hint
                        cell.done = True
                        space_left -= hint
                        stretch_sum -= cell.stretch
                        if cell.expansive:
                            expanding -= 1
                        n -= 1
            if surplus > 0 and surplus >= deficit:
                for cell in cells:
                    if not cell.done and cell.size > cell.maximum:
                        cell.size = cell.maximum
                        cell.done = True
                        space_left -= cell.maximum
                        stretch_sum -= cell.stretch
                        if cell.expansive:
                            expanding -= 1
                        n -= 1
            if not (n > 0 and surplus != deficit):
                break
        if n == 0:
            extra_space = space_left

    extra = _div(extra_space, spacers + 2)
    p = pos + extra
    for cell in cells:
        cell.pos = p
        p += cell.size
        if not cell.empty:
            p += (spacer if spacer >= 0 else cell.spacing) + extra


def _max_exp_calc(maximum, expansive, empty, box_max, box_exp, box_empty):
    if expansive:
        if box_exp:
            maximum = max(maximum, box_max)
    else:
        if box_exp or (empty and (not box_empty or maximum == 0)):
            maximum = box_max
        elif empty == box_empty:
            maximum = min(maximum, box_max)
    return maximum, expansive or box_exp, empty and box_empty


def smart_min_size(hint, min_hint, minimum, maximum, policy):
    w = h = 0
    if policy._h != _IGNORED:
        w = min_hint.width() if policy._h & _SHRINK else max(hint.width(), min_hint.width())
    if policy._v != _IGNORED:
        h = min_hint.height() if policy._v & _SHRINK else max(hint.height(), min_hint.height())
    w, h = min(w, maximum.width()), min(h, maximum.height())
    if minimum.width() > 0:
        w = minimum.width()
    if minimum.height() > 0:
        h = minimum.height()
    return QSize(max(0, w), max(0, h))


def widget_min_size(widget):
    return smart_min_size(widget.sizeHint(), widget.minimumSizeHint(), widget.minimumSize(), widget.maximumSize(),
                          widget._policy)


def smart_max_size(hint, minimum, maximum, policy, align):
    align = int(align)
    if align & _HMASK and align & _VMASK:
        return QSize(QLAYOUTSIZE_MAX, QLAYOUTSIZE_MAX)
    w, h = maximum.width(), maximum.height()
    if w == QWIDGETSIZE_MAX and not align & _HMASK and not policy._h & _GROW:
        w = max(hint.width(), minimum.width())
    if h == QWIDGETSIZE_MAX and not align & _VMASK and not policy._v & _GROW:
        h = max(hint.height(), minimum.height())
    if align & _HMASK:
        w = QLAYOUTSIZE_MAX
    if align & _VMASK:
        h = QLAYOUTSIZE_MAX
    return QSize(w, h)


class QLayoutItem(QtBase):
    def __init__(self, alignment=0):
        self._align = int(alignment) if alignment else 0

    def alignment(self):
        return QEnum(self._align, "", "AlignmentFlag")

    def setAlignment(self, alignment):
        self._align = int(alignment)

    def widget(self):
        return None

    def layout(self):
        return None

    def spacerItem(self):
        return None

    def invalidate(self):
        pass

    def isEmpty(self):
        return True

    def hasHeightForWidth(self):
        return False

    def heightForWidth(self, width):
        return -1

    def minimumHeightForWidth(self, width):
        return self.heightForWidth(width)

    def expandingDirections(self):
        return QEnum(0, "", "Orientation")

    def geometry(self):
        return QRect()

    def setGeometry(self, rect):
        pass

    def sizeHint(self):
        return QSize(0, 0)

    def minimumSize(self):
        return QSize(0, 0)

    def maximumSize(self):
        return QSize(QLAYOUTSIZE_MAX, QLAYOUTSIZE_MAX)

    def controlTypes(self):
        return QSizePolicy.DefaultType


class QSpacerItem(QLayoutItem):
    def __init__(self, width, height, horizontal=QSizePolicy.Minimum, vertical=QSizePolicy.Minimum):
        super().__init__()
        self._w, self._h = int(width), int(height)
        self._policy = QSizePolicy(horizontal, vertical)
        self._rect = QRect()

    def changeSize(self, width, height, horizontal=QSizePolicy.Minimum, vertical=QSizePolicy.Minimum):
        self._w, self._h = int(width), int(height)
        self._policy = QSizePolicy(horizontal, vertical)

    def spacerItem(self):
        return self

    def sizePolicy(self):
        return QSizePolicy(self._policy)

    def isEmpty(self):
        return True

    def expandingDirections(self):
        return self._policy.expandingDirections()

    def sizeHint(self):
        return QSize(self._w, self._h)

    def minimumSize(self):
        return QSize(0 if self._policy._h & _SHRINK else self._w, 0 if self._policy._v & _SHRINK else self._h)

    def maximumSize(self):
        return QSize(QLAYOUTSIZE_MAX if self._policy._h & _GROW else self._w,
                     QLAYOUTSIZE_MAX if self._policy._v & _GROW else self._h)

    def geometry(self):
        return QRect(self._rect)

    def setGeometry(self, rect):
        self._rect = QRect(rect)


class QWidgetItem(QLayoutItem):
    def __init__(self, widget):
        super().__init__()
        self._wid = widget
        self._sizes = None
        self._hfw = {}
        self._container = None
        widget._item = self

    def widget(self):
        return self._wid

    def _clear(self):
        self._sizes = None
        self._hfw = {}

    def invalidate(self):
        pass

    def isEmpty(self):
        wid = self._wid
        return (wid._hidden and not wid._policy._retain) or wid._is_window

    def _measure(self):
        """(hint, minimum, maximum without alignment) of the widget, kept until it calls updateGeometry."""
        sizes = self._sizes
        if sizes is None:
            wid = self._wid
            hint, least = wid.sizeHint(), wid.minimumSizeHint()
            minimum, maximum = QSize(wid._minw, wid._minh), QSize(wid._maxw, wid._maxh)
            policy = wid._policy
            w = max(minimum.width(), min(max(hint.width(), least.width()), maximum.width()))
            h = max(minimum.height(), min(max(hint.height(), least.height()), maximum.height()))
            if policy._h == _IGNORED:
                w = 0
            if policy._v == _IGNORED:
                h = 0
            sizes = (QSize(w, h), smart_min_size(hint, least, minimum, maximum, policy), hint, minimum, maximum)
            self._sizes = sizes
        return sizes

    def sizeHint(self):
        if self.isEmpty():
            return QSize(0, 0)
        return QSize(self._measure()[0])

    def minimumSize(self):
        if self.isEmpty():
            return QSize(0, 0)
        return QSize(self._measure()[1])

    def maximumSize(self):
        if self.isEmpty():
            return QSize(0, 0)
        _, _, hint, minimum, maximum = self._measure()
        return smart_max_size(hint, minimum, maximum, self._wid._policy, self._align)

    def expandingDirections(self):
        if self.isEmpty():
            return QEnum(0, "", "Orientation")
        wid = self._wid
        policy = wid._policy
        value = int(policy.expandingDirections())
        layout = wid._q_layout
        if layout is not None:
            inner = int(layout.expandingDirections())
            if policy._h & _GROW and inner & _H:
                value |= _H
            if policy._v & _GROW and inner & _V:
                value |= _V
        if self._align & _HMASK:
            value &= ~_H
        if self._align & _VMASK:
            value &= ~_V
        return QEnum(value, "", "Orientation")

    def hasHeightForWidth(self):
        if self.isEmpty():
            return False
        return self._wid.hasHeightForWidth()

    def heightForWidth(self, width):
        if self.isEmpty():
            return -1
        cached = self._hfw.get(width)
        if cached is not None:
            return cached
        wid = self._wid
        if wid._q_layout is not None:
            height = wid._q_layout.totalHeightForWidth(width)
        else:
            height = wid.heightForWidth(width)
        height = max(wid._minh, min(height, wid._maxh))
        height = max(0, height)
        if len(self._hfw) > 8:
            self._hfw = {}
        self._hfw[width] = height
        return height

    def geometry(self):
        return self._wid.geometry()

    def setGeometry(self, rect):
        if self.isEmpty():
            return
        wid = self._wid
        limit = self.maximumSize()
        w, h = min(rect.width(), limit.width()), min(rect.height(), limit.height())
        x, y = rect.x(), rect.y()
        align = self._align
        if align & (_HMASK | _VMASK):
            pref = self.sizeHint()
            pw, ph = pref.width(), pref.height()
            if wid._policy._h == _IGNORED:
                pw = max(wid.sizeHint().width(), wid._minw)
            if wid._policy._v == _IGNORED:
                ph = max(wid.sizeHint().height(), wid._minh)
            if align & _HMASK:
                w = min(w, pw)
            if align & _VMASK:
                if self.hasHeightForWidth():
                    h = min(h, self.heightForWidth(w))
                else:
                    h = min(h, ph)
        if align & _RIGHT:
            x += rect.width() - w
        elif not align & _LEFT:
            x += _div(rect.width() - w, 2)
        if align & _BOTTOM:
            y += rect.height() - h
        elif not align & _TOP:
            y += _div(rect.height() - h, 2)
        if x < 0:
            w += x
            x = 0
        if y < 0:
            h += y
            y = 0
        wid._set_geometry(x, y, w, h)

    def controlTypes(self):
        return QSizePolicy.DefaultType


class QLayout(QObject, QLayoutItem):
    SetDefaultConstraint = QEnum(0, "SetDefaultConstraint", "SizeConstraint")
    SetNoConstraint = QEnum(1, "SetNoConstraint", "SizeConstraint")
    SetMinimumSize = QEnum(2, "SetMinimumSize", "SizeConstraint")
    SetFixedSize = QEnum(3, "SetFixedSize", "SizeConstraint")
    SetMaximumSize = QEnum(4, "SetMaximumSize", "SizeConstraint")
    SetMinAndMaxSize = QEnum(5, "SetMinAndMaxSize", "SizeConstraint")

    def __init__(self, parent=None):
        QObject.__init__(self, None)
        self._align = 0
        self._inset = None
        self._spacing = -1
        self._rect = QRect()
        self._top_level = False
        self._activated = True
        self._enabled = True
        self._constraint = QLayout.SetDefaultConstraint
        self._menu_bar = None
        self._owner = None
        if isinstance(parent, QWidget):
            if parent._q_layout is None:
                self._attach(parent, constructing=True)
            else:
                parent.setLayout(self)
        elif isinstance(parent, QLayout):
            parent.addLayout(self)

    # Ownership

    def _attach(self, widget, constructing=False):
        self._owner = widget
        self._top_level = True
        QObject.setParent(self, widget)
        widget._q_layout = self
        if constructing:
            # Qt calls no virtual function of a layout under construction: a subclass has not set up its items.
            QLayout.invalidate(self)
        else:
            self._adopt_widgets(widget)
            self.invalidate()

    def _adopt_widgets(self, owner):
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                break
            index += 1
            wid = item.widget()
            if wid is not None:
                if wid._parent is not owner:
                    self._take_widget(wid, owner)
            else:
                inner = item.layout()
                if inner is not None:
                    inner._adopt_widgets(owner)

    @staticmethod
    def _take_widget(wid, owner):
        need_show = owner._vis and not (wid._hidden and wid._explicit)
        wid.setParent(owner)
        if need_show:
            GUI.timers.set_timeout(wid._show_if_not_hidden, 0)

    def parentWidget(self):
        layout = self
        while layout is not None:
            if layout._top_level:
                return layout._owner
            parent = layout._parent
            layout = parent if isinstance(parent, QLayout) else None
        return None

    def layout(self):
        return self

    def addChildWidget(self, widget):
        owner = self.parentWidget()
        parent = widget.parentWidget()
        if parent is not None and widget._item is not None:
            old = parent._q_layout
            if old is not None:
                old._remove_recursively(widget)
        if owner is not None:
            need_show = owner._vis and not (widget._hidden and widget._explicit)
            if widget._parent is not owner or widget._is_window:
                widget.setParent(owner)
            if need_show:
                GUI.timers.set_timeout(widget._show_if_not_hidden, 0)

    def _remove_recursively(self, widget):
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return False
            if item.widget() is widget:
                self.takeAt(index)
                self.invalidate()
                return True
            inner = item.layout()
            if inner is not None and inner._remove_recursively(widget):
                return True
            index += 1

    def addChildLayout(self, layout):
        if layout._parent is not None:
            note_unimplemented("QLayout", "addChildLayout of a layout that has a parent")
            return
        QObject.setParent(layout, self)
        owner = self.parentWidget()
        if owner is not None:
            layout._adopt_widgets(owner)

    def _forget(self, widget):
        """A child widget left its parent: drop its item."""
        self._remove_recursively(widget)

    # Items

    def count(self):
        return 0

    def itemAt(self, index):
        return None

    def takeAt(self, index):
        return None

    def addItem(self, item):
        pass

    def addWidget(self, widget, *args):
        self.addChildWidget(widget)
        self.addItem(QWidgetItem(widget))

    def _hold(self, item):
        """Remember which layout holds a widget item, so the widget can make exactly that layout look again."""
        if isinstance(item, QWidgetItem):
            item._container = self
        return item

    def indexOf(self, target):
        if target is None:
            return -1
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return -1
            if item is target or item.widget() is target or item.layout() is target:
                return index
            index += 1

    def removeWidget(self, widget):
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return
            if item.widget() is widget:
                self.takeAt(index)
                widget._item = None
                self.invalidate()
                return
            index += 1

    def removeItem(self, target):
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return
            if item is target:
                self.takeAt(index)
                self.invalidate()
                return
            index += 1

    def replaceWidget(self, old, new, *args):
        if old is None or new is None or old is new:
            return None
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return None
            if item.widget() is old:
                break
            inner = item.layout()
            if inner is not None:
                found = inner.replaceWidget(old, new)
                if found is not None:
                    return found
            index += 1
        self.addChildWidget(new)
        fresh = QWidgetItem(new)
        fresh._align = item._align
        self._replace(index, self._hold(fresh))
        if old._item is item:
            old._item = None
        item._container = None
        self.invalidate()
        return item

    def _replace(self, index, item):
        pass

    def isEmpty(self):
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return True
            if not item.isEmpty():
                return False
            index += 1

    def _taken(self, item):
        """Bookkeeping for an item that left the layout."""
        if item is None:
            return None
        inner = item.layout()
        if inner is not None and inner._parent is self:
            QObject.setParent(inner, None)
        wid = item.widget()
        if wid is not None:
            item._container = None
            if wid._item is item:
                wid._item = None
        self.invalidate()
        return item

    # Margins and spacing

    def setContentsMargins(self, *args):
        if len(args) == 1:
            m = args[0]
            margins = (m.left(), m.top(), m.right(), m.bottom())
        else:
            margins = tuple(int(v) for v in args)
        if margins != self._inset:
            self._inset = margins
            self.invalidate()

    def unsetContentsMargins(self):
        self._inset = None
        self.invalidate()

    def _margins(self):
        if self._inset is not None:
            return self._inset
        if self._top_level:
            return (WINDOW_MARGIN if self._owner._is_window else CHILD_MARGIN,) * 4
        return (0, 0, 0, 0)

    def contentsMargins(self):
        return QMargins(*self._margins())

    def getContentsMargins(self):
        return self._margins()

    def contentsRect(self):
        l, t, r, b = self._margins()
        return self._rect.adjusted(l, t, -r, -b)

    def setSpacing(self, spacing):
        if spacing != self._spacing:
            self._spacing = int(spacing)
            self.invalidate()

    def spacing(self):
        if self._spacing >= 0:
            return self._spacing
        parent = self._parent
        if isinstance(parent, QLayout):
            return parent.spacing()
        return DEFAULT_SPACING

    def setSizeConstraint(self, constraint):
        if int(constraint) != int(self._constraint):
            self._constraint = constraint
            self.invalidate()

    def sizeConstraint(self):
        return self._constraint

    def setMenuBar(self, widget):
        if widget is not None:
            self.addChildWidget(widget)
        self._menu_bar = widget

    def menuBar(self):
        return self._menu_bar

    def setEnabled(self, on):
        self._enabled = bool(on)

    def isEnabled(self):
        return self._enabled

    def setAlignment(self, *args):
        if len(args) == 1:
            self._align = int(args[0])
            return True
        target, alignment = args
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                return False
            if item.widget() is target or item.layout() is target:
                item.setAlignment(alignment)
                self.invalidate()
                return True
            index += 1

    # Geometry

    def geometry(self):
        return QRect(self._rect)

    def setGeometry(self, rect):
        self._rect = QRect(rect)

    def invalidate(self):
        self._rect = QRect()
        self.update()

    def update(self):
        """Mark this layout and the layouts around it as out of date. Qt stops at the first layout that is
        already marked and at a hidden owner; here the mark goes all the way up, so a widget tree that is not
        on screen never answers with a size it measured before the change."""
        layout = self
        while layout is not None:
            layout.invalidate_cache()
            was_active = layout._activated
            layout._activated = False
            if layout._top_level:
                owner = layout._owner
                if owner._vis:
                    if was_active:
                        GUI.request_layout(owner)
                elif not owner._is_window:
                    owner._update_geometry(False)
                return
            parent = layout._parent
            layout = parent if isinstance(parent, QLayout) else None

    def expandingDirections(self):
        return QEnum(_H | _V, "", "Orientation")

    def minimumSize(self):
        return QSize(0, 0)

    def maximumSize(self):
        return QSize(QLAYOUTSIZE_MAX, QLAYOUTSIZE_MAX)

    def alignmentRect(self, rect):
        hint = self.sizeHint()
        align = self._align
        # An aligned layout answers with no maximum; the real one is needed here.
        self._align = 0
        most = self.maximumSize()
        self._align = align
        expanding = int(self.expandingDirections())
        w, h = hint.width(), hint.height()
        if expanding & _H or not align & _HMASK:
            w = min(rect.width(), most.width())
        if expanding & _V or not align & _VMASK:
            h = min(rect.height(), most.height())
        elif self.hasHeightForWidth():
            wanted = self.heightForWidth(w)
            if wanted < h:
                h = min(wanted, most.height())
        w, h = min(w, rect.width()), min(h, rect.height())
        x, y = rect.x(), rect.y()
        if align & _BOTTOM:
            y += rect.height() - h
        elif not align & _TOP:
            y += _div(rect.height() - h, 2)
        if align & _RIGHT:
            x += rect.width() - w
        elif not align & _LEFT:
            x += _div(rect.width() - w, 2)
        return QRect(x, y, w, h)

    def _menu_height(self, width):
        bar = self._menu_bar
        if bar is None or bar._hidden:
            return 0
        height = bar.heightForWidth(max(width, bar.minimumWidth()))
        if height == -1:
            height = bar.sizeHint().height()
        least = widget_min_size(bar)
        return min(max(height, least.height()), bar.maximumHeight())

    def _owner_margins(self):
        owner = self._owner
        if owner is None:
            return 0, 0
        m = owner.contentsMargins()
        return m.left() + m.right(), m.top() + m.bottom()

    def totalMinimumSize(self):
        side, top = self._owner_margins() if self._top_level else (0, 0)
        size = self.minimumSize()
        height = self._menu_height(size.width() + side) if self._top_level else 0
        return QSize(size.width() + side, size.height() + top + height)

    def totalSizeHint(self):
        side, top = self._owner_margins() if self._top_level else (0, 0)
        size = self.sizeHint()
        if self.hasHeightForWidth():
            size = QSize(size.width(), self.heightForWidth(size.width() + side))
        height = self._menu_height(size.width()) if self._top_level else 0
        return QSize(size.width() + side, size.height() + top + height)

    def totalMaximumSize(self):
        side, top = self._owner_margins() if self._top_level else (0, 0)
        size = self.maximumSize()
        height = self._menu_height(size.width()) if self._top_level else 0
        if self._top_level:
            size = QSize(min(size.width() + side, QLAYOUTSIZE_MAX), min(size.height() + top + height, QLAYOUTSIZE_MAX))
        return size

    def totalHeightForWidth(self, width):
        side, top = self._owner_margins() if self._top_level else (0, 0)
        height = self.heightForWidth(width - side) + top
        if self._top_level:
            height += self._menu_height(width)
        return height

    def totalMinimumHeightForWidth(self, width):
        side, top = self._owner_margins() if self._top_level else (0, 0)
        height = self.minimumHeightForWidth(width - side) + top
        if self._top_level:
            height += self._menu_height(width)
        return height

    def _invalidate_tree(self):
        self.invalidate_cache()
        index = 0
        while True:
            item = self.itemAt(index)
            if item is None:
                break
            index += 1
            inner = item.layout()
            if inner is not None:
                inner._invalidate_tree()
        self._activated = True

    def invalidate_cache(self):
        self._rect = QRect()

    def _fit(self):
        """Lay the items out in the owner's rectangle."""
        owner = self._owner
        if owner is None:
            return
        rect = owner.contentsRect()
        height = self._menu_height(rect.width())
        top = rect.y()
        self.setGeometry(QRect(rect.x(), top + height, rect.width(), max(0, rect.height() - height)))
        bar = self._menu_bar
        if bar is not None:
            bar._set_geometry(rect.x(), top, rect.width(), height)

    def _resized(self):
        if not self._enabled:
            return
        if self._activated:
            self._fit()
        else:
            self.activate()

    def activate(self):
        if not self._enabled:
            return False
        if not self._top_level:
            parent = self._parent
            return parent.activate() if isinstance(parent, QLayout) else False
        if self._activated:
            return False
        owner = self._owner
        if owner is None or owner._deleted:
            return False
        self._invalidate_tree()
        item = owner._item
        before = item._sizes if item is not None else None
        explicit = owner._explicit_min
        name = getattr(self._constraint, "name", "SetDefaultConstraint")
        if name == "SetFixedSize":
            owner.setFixedSize(self.totalSizeHint())
        elif name == "SetMinimumSize":
            owner.setMinimumSize(self.totalMinimumSize())
        elif name == "SetMaximumSize":
            owner.setMaximumSize(self.totalMaximumSize())
        elif name == "SetMinAndMaxSize":
            owner.setMinimumSize(self.totalMinimumSize())
            owner.setMaximumSize(self.totalMaximumSize())
        elif name == "SetDefaultConstraint":
            width_set, height_set = bool(explicit & 1), bool(explicit & 2)
            if owner._is_window:
                least = self.totalMinimumSize()
                owner.setMinimumSize(owner._minw if width_set else least.width(),
                                     owner._minh if height_set else least.height())
            elif not width_set or not height_set:
                owner.setMinimumSize(owner._minw if width_set else 0, owner._minh if height_set else 0)
        self._fit()
        owner._explicit_min = explicit
        # Qt tells the parent every time. A parent that already measured this widget and would measure the
        # same again has nothing to do, and skipping it keeps one change from running up the whole tree.
        if before is not None and item._sizes is before and not owner.hasHeightForWidth():
            item._sizes = None
            if item._measure() == before:
                return True
        owner.updateGeometry()
        return True


class _BoxItem:
    __slots__ = ("item", "stretch")

    def __init__(self, item, stretch=0):
        self.item = item
        self.stretch = stretch


class QBoxLayout(QLayout):
    LeftToRight = QEnum(0, "LeftToRight", "Direction")
    RightToLeft = QEnum(1, "RightToLeft", "Direction")
    TopToBottom = QEnum(2, "TopToBottom", "Direction")
    BottomToTop = QEnum(3, "BottomToTop", "Direction")
    Down = TopToBottom
    Up = BottomToTop

    def __init__(self, direction=None, parent=None):
        if isinstance(direction, (QWidget, QLayout)) and parent is None:
            direction, parent = None, direction
        self._dir = int(direction) if direction is not None else 0
        self._list = []
        self._dirty = True
        self._cells = []
        self._hfw_width = -1
        self._has_hfw = False
        super().__init__(parent)

    def direction(self):
        return (QBoxLayout.LeftToRight, QBoxLayout.RightToLeft, QBoxLayout.TopToBottom, QBoxLayout.BottomToTop)[
            self._dir]

    def setDirection(self, direction):
        if int(direction) != self._dir:
            self._dir = int(direction)
            self.invalidate()

    def _horizontal(self):
        return self._dir < 2

    # Items

    def count(self):
        return len(self._list)

    def itemAt(self, index):
        if 0 <= index < len(self._list):
            return self._list[index].item
        return None

    def takeAt(self, index):
        if not 0 <= index < len(self._list):
            return None
        return self._taken(self._list.pop(index).item)

    def _replace(self, index, item):
        self._list[index].item = item
        self._dirty = True

    def _insert(self, index, item, stretch=0):
        if index < 0 or index > len(self._list):
            index = len(self._list)
        self._list.insert(index, _BoxItem(self._hold(item), int(stretch)))
        self.invalidate()

    def addItem(self, item):
        self._insert(-1, item)

    def insertItem(self, index, item):
        self._insert(index, item)

    def addWidget(self, widget, stretch=0, alignment=0):
        self.insertWidget(-1, widget, stretch, alignment)

    def insertWidget(self, index, widget, stretch=0, alignment=0):
        self.addChildWidget(widget)
        item = QWidgetItem(widget)
        item._align = int(alignment) if alignment else 0
        self._insert(index, item, stretch)

    def addLayout(self, layout, stretch=0):
        self.insertLayout(-1, layout, stretch)

    def insertLayout(self, index, layout, stretch=0):
        self.addChildLayout(layout)
        self._insert(index, layout, stretch)

    def _spacer(self, size, expanding=False):
        if self._horizontal():
            return QSpacerItem(size, 0, QSizePolicy.Expanding if expanding else QSizePolicy.Fixed,
                               QSizePolicy.Minimum)
        return QSpacerItem(0, size, QSizePolicy.Minimum,
                           QSizePolicy.Expanding if expanding else QSizePolicy.Fixed)

    def addSpacing(self, size):
        self.insertSpacing(-1, size)

    def insertSpacing(self, index, size):
        self._insert(index, self._spacer(int(size)))

    def addStretch(self, stretch=0):
        self.insertStretch(-1, stretch)

    def insertStretch(self, index, stretch=0):
        self._insert(index, self._spacer(0, True), stretch)

    def addSpacerItem(self, item):
        self._insert(-1, item)

    def insertSpacerItem(self, index, item):
        self._insert(index, item)

    def addStrut(self, size):
        if self._horizontal():
            self._insert(-1, QSpacerItem(0, int(size), QSizePolicy.Fixed, QSizePolicy.Minimum))
        else:
            self._insert(-1, QSpacerItem(int(size), 0, QSizePolicy.Minimum, QSizePolicy.Fixed))

    def setStretch(self, index, stretch):
        if 0 <= index < len(self._list) and self._list[index].stretch != stretch:
            self._list[index].stretch = int(stretch)
            self.invalidate()

    def stretch(self, index):
        if 0 <= index < len(self._list):
            return self._list[index].stretch
        return -1

    def setStretchFactor(self, target, stretch):
        for box in self._list:
            if box.item.widget() is target or box.item is target:
                if box.stretch != stretch:
                    box.stretch = int(stretch)
                    self.invalidate()
                return True
        return False

    # Geometry

    def invalidate(self):
        self._dirty = True
        super().invalidate()

    def invalidate_cache(self):
        self._dirty = True
        self._rect = QRect()

    def _setup(self):
        if not self._dirty:
            return
        horizontal = self._horizontal()
        maxw = 0 if horizontal else QLAYOUTSIZE_MAX
        maxh = QLAYOUTSIZE_MAX if horizontal else 0
        minw = minh = hintw = hinth = 0
        horexp = verexp = False
        has_hfw = False
        fixed = self.spacing()
        previous = -1
        cells = []
        for index, box in enumerate(self._list):
            item = box.item
            most, least, hint = item.maximumSize(), item.minimumSize(), item.sizeHint()
            exp = int(item.expandingDirections())
            empty = item.isEmpty()
            spacing = 0
            if not empty:
                spacing = fixed if previous >= 0 else 0
                if previous >= 0:
                    cells[previous].spacing = spacing
                previous = index
            ignore = empty and item.widget() is not None
            cell = _Cell()
            wid = item.widget()
            if horizontal:
                expand = bool(exp & _H) or box.stretch > 0
                horexp = horexp or expand
                maxw += spacing + most.width()
                minw += spacing + least.width()
                hintw += spacing + hint.width()
                if not ignore:
                    maxh, verexp, _ = _max_exp_calc(maxh, verexp, True, most.height(), bool(exp & _V), empty)
                minh = max(minh, least.height())
                hinth = max(hinth, hint.height())
                cell.hint, cell.maximum, cell.minimum = hint.width(), most.width(), least.width()
                cell.stretch = box.stretch or (wid._policy._hs if wid is not None else 0)
            else:
                expand = bool(exp & _V) or box.stretch > 0
                verexp = verexp or expand
                maxh += spacing + most.height()
                minh += spacing + least.height()
                hinth += spacing + hint.height()
                if not ignore:
                    maxw, horexp, _ = _max_exp_calc(maxw, horexp, True, most.width(), bool(exp & _H), empty)
                minw = max(minw, least.width())
                hintw = max(hintw, hint.width())
                cell.hint, cell.maximum, cell.minimum = hint.height(), most.height(), least.height()
                cell.stretch = box.stretch or (wid._policy._vs if wid is not None else 0)
            cell.expansive = expand
            cell.empty = empty
            cell.spacing = 0
            has_hfw = has_hfw or item.hasHeightForWidth()
            cells.append(cell)
        self._cells = cells
        self._has_hfw = has_hfw
        self._expanding = (_H if horexp else 0) | (_V if verexp else 0)
        maxw, maxh = max(maxw, minw), max(maxh, minh)
        hintw = min(max(hintw, minw), maxw)
        hinth = min(max(hinth, minh), maxh)
        l, t, r, b = self._margins()
        self._min = (minw + l + r, minh + t + b)
        self._max = (maxw + l + r, maxh + t + b)
        self._hint = (hintw + l + r, hinth + t + b)
        self._hfw_width = -1
        self._dirty = False

    def sizeHint(self):
        self._setup()
        return QSize(*self._hint)

    def minimumSize(self):
        self._setup()
        return QSize(*self._min)

    def maximumSize(self):
        self._setup()
        w, h = min(self._max[0], QLAYOUTSIZE_MAX), min(self._max[1], QLAYOUTSIZE_MAX)
        if self._align & _HMASK:
            w = QLAYOUTSIZE_MAX
        if self._align & _VMASK:
            h = QLAYOUTSIZE_MAX
        return QSize(w, h)

    def expandingDirections(self):
        self._setup()
        return QEnum(self._expanding, "", "Orientation")

    def hasHeightForWidth(self):
        self._setup()
        return self._has_hfw

    def _calc_hfw(self, width):
        cells = self._cells
        height = least = 0
        if self._horizontal():
            geom_calc(cells, 0, len(cells), 0, width)
            for box, cell in zip(self._list, cells):
                item = box.item
                if item.hasHeightForWidth():
                    height = max(height, item.heightForWidth(cell.size))
                    least = max(least, item.minimumHeightForWidth(cell.size))
                else:
                    height = max(height, item.sizeHint().height())
                    least = max(least, item.minimumSize().height())
        else:
            for box, cell in zip(self._list, cells):
                item = box.item
                if item.hasHeightForWidth():
                    height += item.heightForWidth(width)
                    least += item.minimumHeightForWidth(width)
                else:
                    height += item.sizeHint().height()
                    least += item.minimumSize().height()
                height += cell.spacing
                least += cell.spacing
        self._hfw_width = width
        self._hfw_height = height
        self._hfw_min = least

    def heightForWidth(self, width):
        if not self.hasHeightForWidth():
            return -1
        l, t, r, b = self._margins()
        width -= l + r
        if width != self._hfw_width:
            self._calc_hfw(width)
        return self._hfw_height + t + b

    def minimumHeightForWidth(self, width):
        self.heightForWidth(width)
        if not self._has_hfw:
            return -1
        l, t, r, b = self._margins()
        return self._hfw_min + t + b

    def setGeometry(self, rect):
        if not self._dirty and rect == self._rect:
            return
        old = self._rect
        self._rect = QRect(rect)
        self._setup()
        area = self.alignmentRect(rect) if self._align else rect
        l, t, r, b = self._margins()
        sx, sy = area.x() + l, area.y() + t
        sw, sh = area.width() - (l + r), area.height() - (t + b)
        cells = [cell.copy() for cell in self._cells]
        horizontal = self._horizontal()
        n = len(cells)
        if self._has_hfw and not horizontal:
            for box, cell in zip(self._list, cells):
                item = box.item
                if item.hasHeightForWidth():
                    width = max(item.minimumSize().width(), min(sw, item.maximumSize().width()))
                    cell.hint = cell.minimum = item.heightForWidth(width)
        geom_calc(cells, 0, n, sx if horizontal else sy, sw if horizontal else sh)
        direction = self._dir
        if horizontal:
            reverse = (rect.right() > old.right()) != (direction == 1)
        else:
            reverse = rect.bottom() > old.bottom()
        order = range(n - 1, -1, -1) if reverse else range(n)
        for i in order:
            item, cell = self._list[i].item, cells[i]
            if direction == 0:
                item.setGeometry(QRect(cell.pos, sy, cell.size, sh))
            elif direction == 1:
                item.setGeometry(QRect(sx + sx + sw - 1 - cell.pos - cell.size + 1, sy, cell.size, sh))
            elif direction == 2:
                item.setGeometry(QRect(sx, cell.pos, sw, cell.size))
            else:
                item.setGeometry(QRect(sx, sy + sy + sh - 1 - cell.pos - cell.size + 1, sw, cell.size))


class QHBoxLayout(QBoxLayout):
    def __init__(self, parent=None):
        super().__init__(QBoxLayout.LeftToRight, parent)


class QVBoxLayout(QBoxLayout):
    def __init__(self, parent=None):
        super().__init__(QBoxLayout.TopToBottom, parent)


class _GridBox:
    __slots__ = ("item", "row", "col", "torow", "tocol")

    def __init__(self, item):
        self.item = item
        self.row = self.col = self.torow = self.tocol = 0

    def to_row(self, rows):
        return self.torow if self.torow >= 0 else rows - 1

    def to_col(self, cols):
        return self.tocol if self.tocol >= 0 else cols - 1

    def h_stretch(self):
        wid = self.item.widget()
        return wid._policy._hs if wid is not None else 0

    def v_stretch(self):
        wid = self.item.widget()
        return wid._policy._vs if wid is not None else 0


def _init_empty_multi(chain, start, end):
    for i in range(start, end + 1):
        cell = chain[i]
        if cell.empty and cell.maximum == 0:
            cell.maximum = QWIDGETSIZE_MAX
        cell.empty = False


def _distribute_multi(chain, start, end, min_size, hint_size, stretches, stretch):
    w = wh = most = 0
    for i in range(start, end + 1):
        cell = chain[i]
        w += cell.minimum
        wh += cell.hint
        most += cell.maximum
        if stretches[i] == 0:
            cell.stretch = max(cell.stretch, stretch)
        if i != end:
            w += cell.spacing
            wh += cell.spacing
            most += cell.spacing
    count = end - start + 1
    if most < min_size:
        geom_calc(chain, start, count, 0, min_size)
        pos = 0
        for i in range(start, end + 1):
            cell = chain[i]
            next_pos = min_size if i == end else chain[i + 1].pos
            real = next_pos - pos
            if i != end:
                real -= cell.spacing
            if cell.minimum < real:
                cell.minimum = real
            if cell.maximum < cell.minimum:
                cell.maximum = cell.minimum
            pos = next_pos
    elif w < min_size:
        geom_calc(chain, start, count, 0, min_size)
        for i in range(start, end + 1):
            cell = chain[i]
            if cell.minimum < cell.size:
                cell.minimum = cell.size
    if wh < hint_size:
        geom_calc(chain, start, count, 0, hint_size)
        for i in range(start, end + 1):
            cell = chain[i]
            if cell.hint < cell.size:
                cell.hint = cell.size


class QGridLayout(QLayout):
    def __init__(self, parent=None):
        self._things = []
        self._rr = self._cc = 1
        self._r_stretch = [0]
        self._c_stretch = [0]
        self._r_min = [0]
        self._c_min = [0]
        self._h_spacing = self._v_spacing = -1
        self._need = True
        self._has_hfw = False
        self._hfw_width = -1
        self._next_r = self._next_c = 0
        self._add_vertical = False
        self._row_data = []
        self._col_data = []
        self._hfw_data = None
        super().__init__(parent)

    # Structure

    def _expand(self, rows, cols):
        rows, cols = max(rows, self._rr), max(cols, self._cc)
        for values in (self._r_stretch, self._r_min):
            values.extend([0] * (rows - len(values)))
        for values in (self._c_stretch, self._c_min):
            values.extend([0] * (cols - len(values)))
        self._rr, self._cc = rows, cols

    def _set_dirty(self):
        self._need = True
        self._hfw_width = -1

    def rowCount(self):
        return self._rr

    def columnCount(self):
        return self._cc

    def count(self):
        return len(self._things)

    def itemAt(self, index):
        if 0 <= index < len(self._things):
            return self._things[index].item
        return None

    def takeAt(self, index):
        if not 0 <= index < len(self._things):
            return None
        return self._taken(self._things.pop(index).item)

    def _replace(self, index, item):
        self._things[index].item = item
        self._set_dirty()

    def itemAtPosition(self, row, column):
        for box in self._things:
            if box.row <= row <= box.to_row(self._rr) and box.col <= column <= box.to_col(self._cc):
                return box.item
        return None

    def getItemPosition(self, index):
        if not 0 <= index < len(self._things):
            return (-1, -1, -1, -1)
        box = self._things[index]
        return (box.row, box.col, box.to_row(self._rr) - box.row + 1, box.to_col(self._cc) - box.col + 1)

    def _add(self, item, row, col, row_span=1, col_span=1, alignment=0):
        if alignment:
            item._align = int(alignment)
        box = _GridBox(self._hold(item))
        to_row = -1 if row_span < 0 else row + row_span - 1
        to_col = -1 if col_span < 0 else col + col_span - 1
        self._expand(max(row, to_row) + 1, max(col, to_col) + 1)
        box.row, box.col, box.torow, box.tocol = row, col, to_row, to_col
        self._things.append(box)
        self._set_dirty()
        last_row = to_row if to_row >= 0 else self._rr - 1
        last_col = to_col if to_col >= 0 else self._cc - 1
        if self._add_vertical:
            if last_col > self._next_c or last_col == self._next_c and last_row >= self._next_r:
                self._next_r, self._next_c = last_row + 1, last_col
                if self._next_r >= self._rr:
                    self._next_r, self._next_c = 0, self._next_c + 1
        elif last_row > self._next_r or last_row == self._next_r and last_col >= self._next_c:
            self._next_r, self._next_c = last_row, last_col + 1
            if self._next_c >= self._cc:
                self._next_c, self._next_r = 0, self._next_r + 1
        self.invalidate()

    def addItem(self, item, row=None, column=None, row_span=1, column_span=1, alignment=0):
        if row is None:
            row, column = self._next_r, self._next_c
        self._add(item, row, column, row_span, column_span, alignment)

    def _place(self, item, row, column, args, alignment):
        """addWidget and addLayout take (row, column[, alignment]) or (row, column, rowSpan, columnSpan
        [, alignment])."""
        if row is None:
            self._add(item, self._next_r, self._next_c, 1, 1, alignment)
        elif len(args) >= 2:
            self._add(item, row, column, args[0], args[1], args[2] if len(args) > 2 else alignment)
        else:
            self._add(item, row, column, 1, 1, args[0] if args else alignment)

    def addWidget(self, widget, row=None, column=None, *args, alignment=0):
        self.addChildWidget(widget)
        self._place(QWidgetItem(widget), row, column, args, alignment)

    def addLayout(self, layout, row=None, column=None, *args, alignment=0):
        self.addChildLayout(layout)
        self._place(layout, row, column, args, alignment)

    def setRowStretch(self, row, stretch):
        self._expand(row + 1, 0)
        self._r_stretch[row] = int(stretch)
        self.invalidate()

    def setColumnStretch(self, column, stretch):
        self._expand(0, column + 1)
        self._c_stretch[column] = int(stretch)
        self.invalidate()

    def rowStretch(self, row):
        return self._r_stretch[row] if 0 <= row < self._rr else 0

    def columnStretch(self, column):
        return self._c_stretch[column] if 0 <= column < self._cc else 0

    def setRowMinimumHeight(self, row, height):
        self._expand(row + 1, 0)
        self._r_min[row] = int(height)
        self.invalidate()

    def setColumnMinimumWidth(self, column, width):
        self._expand(0, column + 1)
        self._c_min[column] = int(width)
        self.invalidate()

    def rowMinimumHeight(self, row):
        return self._r_min[row] if 0 <= row < self._rr else 0

    def columnMinimumWidth(self, column):
        return self._c_min[column] if 0 <= column < self._cc else 0

    def setHorizontalSpacing(self, spacing):
        self._h_spacing = int(spacing)
        self.invalidate()

    def setVerticalSpacing(self, spacing):
        self._v_spacing = int(spacing)
        self.invalidate()

    def horizontalSpacing(self):
        return self._h_spacing if self._h_spacing >= 0 else QLayout.spacing(self)

    def verticalSpacing(self):
        return self._v_spacing if self._v_spacing >= 0 else QLayout.spacing(self)

    def setSpacing(self, spacing):
        self._h_spacing = self._v_spacing = int(spacing)
        self.invalidate()

    def spacing(self):
        h = self.horizontalSpacing()
        return h if h == self.verticalSpacing() else -1

    def setOriginCorner(self, corner):
        pass

    def cellRect(self, row, column):
        if not (0 <= row < len(self._row_data) and 0 <= column < len(self._col_data)):
            return QRect()
        rows = self._hfw_data if self._has_hfw and self._hfw_data else self._row_data
        return QRect(self._col_data[column].pos, rows[row].pos, self._col_data[column].size, rows[row].size)

    # Geometry

    def invalidate(self):
        self._set_dirty()
        super().invalidate()

    def invalidate_cache(self):
        self._set_dirty()
        self._rect = QRect()

    def _add_data(self, box, hint, least, most, rows, cols):
        item = box.item
        empty = item.isEmpty()
        if empty and item.widget() is not None:
            return
        exp = int(item.expandingDirections())
        if cols:
            cell = self._col_data[box.col]
            if not self._c_stretch[box.col]:
                cell.stretch = max(cell.stretch, box.h_stretch())
            cell.hint = max(hint.width(), cell.hint)
            cell.minimum = max(least.width(), cell.minimum)
            cell.maximum, cell.expansive, cell.empty = _max_exp_calc(
                cell.maximum, cell.expansive, cell.empty, most.width(), bool(exp & _H), empty)
        if rows:
            cell = self._row_data[box.row]
            if not self._r_stretch[box.row]:
                cell.stretch = max(cell.stretch, box.v_stretch())
            cell.hint = max(hint.height(), cell.hint)
            cell.minimum = max(least.height(), cell.minimum)
            cell.maximum, cell.expansive, cell.empty = _max_exp_calc(
                cell.maximum, cell.expansive, cell.empty, most.height(), bool(exp & _V), empty)

    def _setup_spacings(self, chain, grid, fixed, vertical):
        rr, cc = self._rr, self._cc
        lines, cross = (rr, cc) if vertical else (cc, rr)
        for c in range(cross):
            previous_box = None
            previous = -1
            for r in range(lines):
                if chain[r].empty:
                    continue
                box = grid[r * cc + c] if vertical else grid[c * cc + r]
                if previous != -1 and (box is None or previous_box is not box):
                    spacing = fixed
                    if vertical and box is not None and box.item.isEmpty():
                        spacing = 0
                    if spacing > chain[previous].spacing:
                        chain[previous].spacing = spacing
                previous_box = box
                previous = r

    def _setup(self):
        if not self._need:
            return
        rr, cc = self._rr, self._cc
        self._has_hfw = False
        rows = []
        for i in range(rr):
            cell = _Cell(self._r_stretch[i], self._r_min[i])
            cell.maximum = QLAYOUTSIZE_MAX if self._r_stretch[i] else self._r_min[i]
            rows.append(cell)
        cols = []
        for i in range(cc):
            cell = _Cell(self._c_stretch[i], self._c_min[i])
            cell.maximum = QLAYOUTSIZE_MAX if self._c_stretch[i] else self._c_min[i]
            cols.append(cell)
        self._row_data, self._col_data = rows, cols
        grid = [None] * (rr * cc)
        sizes = []
        has_multi = False
        for box in self._things:
            item = box.item
            least, hint, most = item.minimumSize(), item.sizeHint(), item.maximumSize()
            sizes.append((least, hint, most))
            if item.hasHeightForWidth():
                self._has_hfw = True
            to_row, to_col = box.to_row(rr), box.to_col(cc)
            if box.row == to_row:
                self._add_data(box, hint, least, most, True, False)
            else:
                _init_empty_multi(rows, box.row, to_row)
                has_multi = True
            if box.col == to_col:
                self._add_data(box, hint, least, most, False, True)
            else:
                _init_empty_multi(cols, box.col, to_col)
                has_multi = True
            for r in range(box.row, to_row + 1):
                for c in range(box.col, to_col + 1):
                    grid[r * cc + c] = box
        self._setup_spacings(cols, grid, self.horizontalSpacing(), False)
        self._setup_spacings(rows, grid, self.verticalSpacing(), True)
        if has_multi:
            for box, (least, hint, most) in zip(self._things, sizes):
                to_row, to_col = box.to_row(rr), box.to_col(cc)
                if box.row != to_row:
                    _distribute_multi(rows, box.row, to_row, least.height(), hint.height(), self._r_stretch,
                                      box.v_stretch())
                if box.col != to_col:
                    _distribute_multi(cols, box.col, to_col, least.width(), hint.width(), self._c_stretch,
                                      box.h_stretch())
        for cell in rows:
            cell.expansive = cell.expansive or cell.stretch > 0
        for cell in cols:
            cell.expansive = cell.expansive or cell.stretch > 0
        self._hfw_width = -1
        self._need = False

    def _find_size(self, name):
        self._setup()
        w = sum(getattr(cell, name) + cell.spacing for cell in self._col_data)
        h = sum(getattr(cell, name) + cell.spacing for cell in self._row_data)
        return min(QLAYOUTSIZE_MAX, w), min(QLAYOUTSIZE_MAX, h)

    def sizeHint(self):
        w, h = self._find_size("hint")
        l, t, r, b = self._margins()
        return QSize(w + l + r, h + t + b)

    def minimumSize(self):
        w, h = self._find_size("minimum")
        l, t, r, b = self._margins()
        return QSize(w + l + r, h + t + b)

    def maximumSize(self):
        w, h = self._find_size("maximum")
        l, t, r, b = self._margins()
        w, h = min(w + l + r, QLAYOUTSIZE_MAX), min(h + t + b, QLAYOUTSIZE_MAX)
        if self._align & _HMASK:
            w = QLAYOUTSIZE_MAX
        if self._align & _VMASK:
            h = QLAYOUTSIZE_MAX
        return QSize(w, h)

    def expandingDirections(self):
        self._setup()
        value = 0
        if any(cell.expansive for cell in self._row_data):
            value |= _V
        if any(cell.expansive for cell in self._col_data):
            value |= _H
        return QEnum(value, "", "Orientation")

    def hasHeightForWidth(self):
        self._setup()
        return self._has_hfw

    def _recalc_hfw(self, width):
        rr, cc = self._rr, self._cc
        cols = self._col_data
        data = []
        for i, cell in enumerate(self._row_data):
            copy = cell.copy()
            copy.minimum = copy.hint = self._r_min[i]
            data.append(copy)
        for step in (0, 1):
            for box in self._things:
                item = box.item
                r1, c1, r2, c2 = box.row, box.col, box.to_row(rr), box.to_col(cc)
                w = cols[c2].pos + cols[c2].size - cols[c1].pos
                if r1 == r2:
                    if step == 0:
                        cell = data[r1]
                        if item.hasHeightForWidth():
                            hint = item.heightForWidth(w)
                            cell.hint = max(hint, cell.hint)
                            cell.minimum = max(hint, cell.minimum)
                        else:
                            cell.hint = max(item.sizeHint().height(), cell.hint)
                            cell.minimum = max(item.minimumSize().height(), cell.minimum)
                elif step == 0:
                    _init_empty_multi(data, r1, r2)
                else:
                    hint, least = item.sizeHint().height(), item.minimumSize().height()
                    if item.hasHeightForWidth():
                        height = item.heightForWidth(w)
                        hint, least = max(hint, height), max(least, height)
                    _distribute_multi(data, r1, r2, least, hint, self._r_stretch, box.v_stretch())
        for cell in data:
            cell.expansive = cell.expansive or cell.stretch > 0
        self._hfw_data = data
        self._hfw_width = width
        self._hfw_height = min(QLAYOUTSIZE_MAX, sum(cell.hint + cell.spacing for cell in data))
        self._hfw_min = min(QLAYOUTSIZE_MAX, sum(cell.minimum + cell.spacing for cell in data))

    def heightForWidth(self, width):
        self._setup()
        if not self._has_hfw:
            return -1
        l, t, r, b = self._margins()
        inner = width - (l + r)
        if inner != self._hfw_width:
            geom_calc(self._col_data, 0, self._cc, 0, inner)
            self._recalc_hfw(inner)
        return self._hfw_height + t + b

    def minimumHeightForWidth(self, width):
        self.heightForWidth(width)
        if not self._has_hfw:
            return -1
        l, t, r, b = self._margins()
        return self._hfw_min + t + b

    def setGeometry(self, rect):
        if not self._need and rect == self._rect:
            return
        old = self._rect
        area = self.alignmentRect(rect) if self._align else rect
        self._setup()
        l, t, r, b = self._margins()
        x0, y0 = area.x() + l, area.y() + t
        w0, h0 = area.width() - (l + r), area.height() - (t + b)
        rr, cc = self._rr, self._cc
        cols = self._col_data
        geom_calc(cols, 0, cc, x0, w0)
        if self._has_hfw:
            self._recalc_hfw(w0)
            rows = self._hfw_data
        else:
            rows = self._row_data
        geom_calc(rows, 0, rr, y0, h0)
        bottom, right = y0 + h0 - 1, x0 + w0 - 1
        reverse = bottom > old.bottom() or (bottom == old.bottom() and right > old.right())
        things = reversed(self._things) if reverse else self._things
        for box in things:
            r2, c2 = box.to_row(rr), box.to_col(cc)
            x, y = cols[box.col].pos, rows[box.row].pos
            box.item.setGeometry(QRect(x, y, cols[c2].pos + cols[c2].size - x, rows[r2].pos + rows[r2].size - y))
        self._rect = QRect(rect)


class _FormCell:
    """The label or the field of a form row, with what the layout passes worked out for it."""

    __slots__ = ("item", "full_row", "shown", "is_hfw", "least", "hint", "most", "gap", "beside", "v_index",
                 "pos", "width")

    def __init__(self, item, full_row=False):
        self.item = item
        self.full_row = full_row
        self.shown = True
        self.is_hfw = False
        self.least = self.hint = self.most = QSize(0, 0)
        self.gap = 0
        self.beside = False
        self.v_index = -1
        self.pos = 0
        self.width = 0

    def hidden(self):
        wid = self.item.widget()
        return not self.shown or (wid is not None and wid._hidden)

    def v_stretch(self):
        wid = self.item.widget()
        return wid._policy._vs if wid is not None else 0

    def set_shown(self, on):
        self.shown = on
        wid = self.item.widget()
        if wid is not None:
            wid.setVisible(on)
            return
        inner = self.item.layout()
        if inner is not None:
            for index in range(inner.count()):
                child = inner.itemAt(index).widget()
                if child is not None:
                    child.setVisible(on)


class _TakenRow:
    def __init__(self, label, field):
        self.labelItem = label
        self.fieldItem = field


_NO_SIZE = QSize(-1, -1)


class QFormLayout(QLayout):
    """Rows of a label and a field. The label column is as wide as the widest label."""

    def __init__(self, parent=None):
        self._rows = []
        self._h_spacing = self._v_spacing = -1
        self._wrap = 0
        self._growth = 2
        self._label_align = _LEFT
        self._form_align = _LEFT | _TOP
        self._dirty = self._sizes_dirty = True
        self._layout_width = -1
        self._chain = []
        self._hfw_chain = []
        self._hfw_width = -1
        self._hfw_height = self._hfw_min = 0
        self._hints = None
        self._max_label = 0
        self._form_max = -1
        super().__init__(parent)

    # Rows

    def _cell(self, thing, full_row=False):
        if thing is None:
            return None
        if isinstance(thing, str):
            from ._controls import QLabel
            thing = QLabel(thing)
        if isinstance(thing, QWidget):
            self.addChildWidget(thing)
            return _FormCell(self._hold(QWidgetItem(thing)), full_row)
        if isinstance(thing, QLayout):
            self.addChildLayout(thing)
        return _FormCell(self._hold(thing), full_row)

    def insertRow(self, row, *args):
        if row < 0 or row > len(self._rows):
            row = len(self._rows)
        if len(args) == 1:
            entry = [None, self._cell(args[0], True)]
        else:
            label, field = args
            if isinstance(label, str):
                from ._controls import QLabel
                label = QLabel(label)
                if isinstance(field, QWidget):
                    label.setBuddy(field)
            entry = [self._cell(label), self._cell(field)]
        self._rows.insert(row, entry)
        self.invalidate()

    def addRow(self, *args):
        self.insertRow(-1, *args)

    def setWidget(self, row, role, widget):
        self._set(row, role, widget)

    def setLayout(self, row, role, layout):
        self._set(row, role, layout)

    def setItem(self, row, role, item):
        self._set(row, role, item)

    def _set(self, row, role, thing):
        while len(self._rows) <= row:
            self._rows.append([None, None])
        entry = self._rows[row]
        role = int(role)
        if role == 2:
            entry[0], entry[1] = None, self._cell(thing, True)
        else:
            entry[role] = self._cell(thing)
        self.invalidate()

    def rowCount(self):
        return len(self._rows)

    def _cells(self):
        return [cell for entry in self._rows for cell in entry if cell is not None]

    def count(self):
        return len(self._cells())

    def itemAt(self, *args):
        if len(args) == 2:
            row, role = args[0], int(args[1])
            if not 0 <= row < len(self._rows):
                return None
            label, field = self._rows[row]
            if role == 2:
                return field.item if field is not None and field.full_row else None
            cell = label if role == 0 else field
            return cell.item if cell is not None else None
        cells = self._cells()
        index = args[0]
        return cells[index].item if 0 <= index < len(cells) else None

    def takeAt(self, index):
        cells = self._cells()
        if not 0 <= index < len(cells):
            return None
        target = cells[index]
        for entry in self._rows:
            for slot in (0, 1):
                if entry[slot] is target:
                    entry[slot] = None
        return self._taken(target.item)

    def _replace(self, index, item):
        self._cells()[index].item = item
        self._dirty = self._sizes_dirty = True

    def addItem(self, item):
        self._rows.append([None, _FormCell(self._hold(item), True)])
        self.invalidate()

    def _row_of(self, target):
        for index, entry in enumerate(self._rows):
            for cell in entry:
                if cell is not None and (cell.item is target or cell.item.widget() is target):
                    return index
        return -1

    def _row_index(self, row):
        if isinstance(row, (QWidget, QLayoutItem)):
            row = self._row_of(row)
        return row if 0 <= row < len(self._rows) else -1

    def takeRow(self, row):
        row = self._row_index(row)
        if row < 0:
            return _TakenRow(None, None)
        label, field = self._rows.pop(row)
        for cell in (label, field):
            if cell is not None:
                self._taken(cell.item)
        self.invalidate()
        return _TakenRow(label.item if label is not None else None, field.item if field is not None else None)

    def removeRow(self, row):
        taken = self.takeRow(row)
        for item in (taken.labelItem, taken.fieldItem):
            if item is None:
                continue
            if item.widget() is not None:
                item.widget().deleteLater()
            elif item.layout() is not None:
                _delete_layout(item.layout())

    def getWidgetPosition(self, widget):
        row = self._row_of(widget)
        if row < 0:
            return (-1, QFormLayout.LabelRole)
        label, field = self._rows[row]
        if field is not None and field.full_row:
            return (row, QFormLayout.SpanningRole)
        if label is not None and label.item.widget() is widget:
            return (row, QFormLayout.LabelRole)
        return (row, QFormLayout.FieldRole)

    getLayoutPosition = getWidgetPosition

    def getItemPosition(self, index):
        cells = self._cells()
        if not 0 <= index < len(cells):
            return (-1, QFormLayout.LabelRole)
        return self.getWidgetPosition(cells[index].item)

    def labelForField(self, field):
        row = self._row_of(field)
        if row < 0:
            return None
        label, cell = self._rows[row]
        if label is None or cell is None or (cell.item is not field and cell.item.widget() is not field):
            return None
        return label.item.widget()

    def setRowVisible(self, row, on):
        row = self._row_index(row)
        if row < 0:
            return
        changed = False
        for cell in self._rows[row]:
            if cell is not None:
                changed = changed or cell.shown != bool(on)
                cell.set_shown(bool(on))
        if changed:
            self.invalidate()

    def isRowVisible(self, row):
        row = self._row_index(row)
        return row >= 0 and self._row_shown(*self._rows[row])

    @staticmethod
    def _row_shown(label, field):
        return (label is not None and not label.hidden()) or (field is not None and not field.hidden())

    # Options

    def setFieldGrowthPolicy(self, policy):
        if int(policy) != self._growth:
            self._growth = int(policy)
            self.invalidate()

    def fieldGrowthPolicy(self):
        return QFormLayout.FieldGrowthPolicy(self._growth)

    def setRowWrapPolicy(self, policy):
        if int(policy) != self._wrap:
            self._wrap = int(policy)
            self.invalidate()

    def rowWrapPolicy(self):
        return QFormLayout.RowWrapPolicy(self._wrap)

    def setLabelAlignment(self, alignment):
        if int(alignment) != self._label_align:
            self._label_align = int(alignment)
            self.invalidate()

    def labelAlignment(self):
        return QEnum(self._label_align, "", "AlignmentFlag")

    def setFormAlignment(self, alignment):
        if int(alignment) != self._form_align:
            self._form_align = int(alignment)
            self.invalidate()

    def formAlignment(self):
        return QEnum(self._form_align, "", "AlignmentFlag")

    def setHorizontalSpacing(self, spacing):
        if int(spacing) != self._h_spacing:
            self._h_spacing = int(spacing)
            self.invalidate()

    def setVerticalSpacing(self, spacing):
        if int(spacing) != self._v_spacing:
            self._v_spacing = int(spacing)
            self.invalidate()

    def horizontalSpacing(self):
        return self._h_spacing if self._h_spacing >= 0 else QLayout.spacing(self)

    def verticalSpacing(self):
        return self._v_spacing if self._v_spacing >= 0 else QLayout.spacing(self)

    def setSpacing(self, spacing):
        self._h_spacing = self._v_spacing = int(spacing)
        self.invalidate()

    def spacing(self):
        h = self.horizontalSpacing()
        return h if h == self.verticalSpacing() else -1

    # Geometry

    def invalidate(self):
        self.invalidate_cache()
        QLayout.invalidate(self)

    def invalidate_cache(self):
        self._dirty = self._sizes_dirty = True
        self._hints = None
        self._form_max = -1
        self._hfw_width = -1
        self._layout_width = -1
        self._rect = QRect()

    def _measure_cell(self, cell, full_row):
        item = cell.item
        cell.least, cell.hint, cell.most = item.minimumSize(), item.sizeHint(), item.maximumSize()
        growth = self._growth
        if not full_row and (growth == 0 or (growth == 1 and not int(item.expandingDirections()) & _H)):
            cell.most = QSize(cell.hint.width(), cell.most.height())
        cell.is_hfw = item.hasHeightForWidth()

    def _update_sizes(self):
        if not self._sizes_dirty:
            return
        wrap = self._wrap
        h_gap = 0 if wrap == 2 else self.horizontalSpacing()
        has_hfw = expand_h = expand_v = False
        min_label = min_field = min_full = hint_label = hint_field = hint_full = 0
        for label, field in self._rows:
            if label is None and field is None:
                continue
            for cell in (label, field):
                if cell is None:
                    continue
                self._measure_cell(cell, cell is field and label is None and cell.full_row)
                has_hfw = has_hfw or cell.is_hfw
                directions = int(cell.item.expandingDirections())
                expand_v = expand_v or bool(directions & _V)
                expand_h = expand_h or bool(directions & _H)
            if label is not None:
                min_label = max(min_label, label.least.width())
                hint_label = max(hint_label, label.hint.width())
            if field is not None:
                field.gap = 0 if label is None and field.full_row else h_gap
                if field.full_row:
                    min_full = max(min_full, field.least.width())
                    hint_full = max(hint_full, field.hint.width())
                else:
                    min_field = max(min_field, field.least.width() + field.gap)
                    hint_field = max(hint_field, field.hint.width() + field.gap)
        if wrap == 2:
            self._sh_width = max(hint_label, hint_full, hint_field)
            self._min_width = max(min_label, min_full, min_field)
            self._thresh = 0
        elif wrap == 0:
            self._sh_width = max(hint_label + hint_field, hint_full)
            self._min_width = max(min_label + min_field, min_full)
            self._thresh = QWIDGETSIZE_MAX
        else:
            self._sh_width = max(hint_label + hint_field, hint_full)
            # The narrowest width is the one with every row wrapped; else no width would ever wrap a row.
            self._min_width = max(min_label, min_full, min_field)
            self._thresh = hint_label + min_field
        self._expand = (_H if expand_h else 0) | (_V if expand_v else 0)
        self._has_hfw = has_hfw
        self._max_label = hint_label
        self._sizes_dirty = False

    @staticmethod
    def _struct(cell):
        out = _Cell(cell.v_stretch(), cell.least.height())
        out.hint = cell.hint.height()
        out.maximum = cell.most.height()
        out.expansive = bool(int(cell.item.expandingDirections()) & _V)
        out.empty = False
        return out

    def _setup_vertical(self, width):
        if ((width == self._layout_width or (width >= self._thresh and self._layout_width >= self._thresh))
                and not self._dirty and not self._sizes_dirty):
            return
        self._layout_width = width
        wrap_all = self._wrap == 2
        v_gap = self.verticalSpacing()
        self._update_sizes()

        # Pairs that are split do not count, so this can differ from the width the size hint used.
        max_label = 0
        if not wrap_all:
            widest_field = 0
            for label, field in self._rows:
                if (label is not None and field is not None and label.hint.width() > max_label
                        and label.hint.width() + field.least.width() <= width):
                    max_label = label.hint.width()
                if field is not None:
                    widest_field = max(widest_field, field.least.width() + field.gap)
            if max_label + widest_field > width:
                max_label = max(0, width - widest_field)
        else:
            max_label = width
        self._max_label = max_label

        chain = [_Cell()]
        add_stretch = True

        def push(struct):
            if len(chain) > 1:
                chain[-1].spacing = v_gap
            chain.append(struct)
            return len(chain) - 1

        for label, field in self._rows:
            if not self._row_shown(label, field):
                for cell in (label, field):
                    if cell is not None:
                        cell.v_index = -1
                continue
            min1 = label.least if label is not None else _NO_SIZE
            hint1 = label.hint if label is not None else _NO_SIZE
            min2 = field.least if field is not None else _NO_SIZE
            hint2 = field.hint if field is not None else _NO_SIZE
            split = self._wrap == 1 and (max_label < hint1.width() or width < max_label + min2.width())
            if wrap_all or split:
                for cell in (label, field):
                    if cell is None:
                        continue
                    cell.v_index = push(self._struct(cell))
                    cell.beside = False
                    if chain[-1].stretch > 0:
                        add_stretch = False
                continue
            most1 = most2 = QWIDGETSIZE_MAX
            stretch1 = stretch2 = 0
            expanding = False
            if label is not None:
                most1 = label.most.height()
                expanding = bool(int(label.item.expandingDirections()) & _V)
                label.beside = field is not None
                stretch1 = label.v_stretch()
            if field is not None:
                most2 = field.most.height()
                expanding = expanding or bool(int(field.item.expandingDirections()) & _V)
                field.beside = label is not None or not field.full_row
                stretch2 = field.v_stretch()
            struct = _Cell(max(stretch1, stretch2), max(min1.height(), min2.height()))
            struct.hint = max(hint1.height(), hint2.height())
            struct.maximum = min(most1, most2)
            struct.expansive = expanding or struct.stretch > 0
            struct.empty = False
            index = push(struct)
            for cell in (label, field):
                if cell is not None:
                    cell.v_index = index
            if struct.stretch > 0:
                add_stretch = False

        if add_stretch:
            align = self._form_align
            if not align & _BOTTOM:
                bottom = _Cell(1, 0)
                bottom.expansive = True
                chain.append(bottom)
            if align & (int(Qt.AlignVCenter) | _BOTTOM):
                chain[0] = _Cell(1, 0)
                chain[0].expansive = True
        self._chain = chain
        self._dirty = False

    def _setup_horizontal(self, width):
        wrap_all = self._wrap == 2
        max_label = self._max_label
        widest = 0
        for label, field in self._rows:
            if label is None and field is None:
                continue
            if label is not None:
                label.width = max_label if field is not None and label.beside else label.hint.width()
                label.pos = 0
            if field is not None:
                room = width - max_label - field.gap
                if not field.beside and (wrap_all or (label is None and field.full_row)
                                         or field.hint.width() > room):
                    field.width, field.pos = width, 0
                else:
                    field.width, field.pos = room, width - room
                widest = max(widest, field.most.width())
        self._form_max = max_label + widest

    def _setup_hfw(self):
        chain = [cell.copy() for cell in self._chain]
        for label, field in self._rows:
            if not self._row_shown(label, field):
                continue
            if label is not None and label.v_index > -1:
                struct = chain[label.v_index]
                if label.is_hfw:
                    struct.minimum = struct.hint = label.item.heightForWidth(label.width)
                else:
                    struct.hint, struct.minimum = label.hint.height(), label.least.height()
            if field is not None and field.v_index > -1:
                struct = chain[field.v_index]
                if field.is_hfw:
                    wanted = least = field.item.heightForWidth(field.width)
                else:
                    wanted, least = field.hint.height(), field.least.height()
                if field.beside and label is not None:
                    struct.hint = max(wanted, struct.hint)
                    struct.minimum = max(least, struct.minimum)
                else:
                    struct.hint, struct.minimum = wanted, least
        self._hfw_chain = chain

    def _recalc_hfw(self, width):
        self._setup_hfw()
        height = least = 0
        for struct in self._hfw_chain:
            height += struct.hint + struct.spacing
            least += struct.minimum + struct.spacing
        self._hfw_width = width
        self._hfw_height = min(QLAYOUTSIZE_MAX, height)
        self._hfw_min = min(QLAYOUTSIZE_MAX, least)

    def _calc_hints(self):
        if self._hints is not None:
            return self._hints
        l, t, r, b = self._margins()
        self._update_sizes()
        self._setup_vertical(QLAYOUTSIZE_MAX)
        height = least = t + b
        for struct in self._chain:
            height += struct.hint + struct.spacing
            least += struct.minimum + struct.spacing
        self._hints = (QSize(min(self._min_width + l + r, QLAYOUTSIZE_MAX), min(least, QLAYOUTSIZE_MAX)),
                       QSize(min(self._sh_width + l + r, QLAYOUTSIZE_MAX), min(height, QLAYOUTSIZE_MAX)))
        return self._hints

    def minimumSize(self):
        return QSize(self._calc_hints()[0])

    def sizeHint(self):
        return QSize(self._calc_hints()[1])

    def expandingDirections(self):
        self._update_sizes()
        return QEnum(self._expand, "", "Orientation")

    def hasHeightForWidth(self):
        self._update_sizes()
        return self._has_hfw or self._wrap == 1

    def heightForWidth(self, width):
        if not self.hasHeightForWidth():
            return -1
        l, t, r, b = self._margins()
        target = width - l - r
        if self._hfw_width != target:
            self._setup_vertical(target)
            self._setup_horizontal(target)
            self._recalc_hfw(target)
        return self._hfw_height + t + b

    def setGeometry(self, rect):
        if not self._dirty and rect == self._rect:
            return
        l, t, r, b = self._margins()
        inner = rect.adjusted(l, t, -r, -b)
        hfw = self.hasHeightForWidth()
        self._setup_vertical(inner.width())
        self._setup_horizontal(inner.width())
        if hfw:
            if self._hfw_width != inner.width():
                self._recalc_hfw(inner.width())
            chain = [cell.copy() for cell in self._hfw_chain]
        else:
            chain = [cell.copy() for cell in self._chain]
        geom_calc(chain, 0, len(chain), inner.y(), inner.height())
        self._arrange(chain, inner)
        self._rect = QRect(rect)

    def _arrange(self, chain, rect):
        align = self._form_align
        offset = 0
        spare = rect.width() - self._form_max
        if align & (int(Qt.AlignHCenter) | _RIGHT) and spare > 0:
            offset = spare >> 1 if align & int(Qt.AlignHCenter) else spare
        for label, field in self._rows:
            if not self._row_shown(label, field):
                continue
            if label is not None and label.v_index > -1:
                struct = chain[label.v_index]
                height = struct.size
                if not int(label.item.expandingDirections()) & _V:
                    # Next to a tall field the label sits at the top, with a little room above the text.
                    height = min(height, _div(label.hint.height() * 7, 4), label.most.height())
                width = min(label.width, label.hint.width())
                x = offset + rect.x() + label.pos
                if self._label_align & _RIGHT:
                    x += label.width - width
                elif self._label_align & int(Qt.AlignHCenter):
                    x += _div(label.width, 2) - _div(width, 2)
                label.item.setGeometry(QRect(x, struct.pos, width, height))
            if field is not None and field.v_index > -1:
                struct = chain[field.v_index]
                width, height = field.width, struct.size
                if field.most.width() >= 0 and field.most.height() >= 0:
                    width, height = min(width, field.most.width()), min(height, field.most.height())
                field.item.setGeometry(QRect(field.pos + offset + rect.x(), struct.pos, width, height))


def _delete_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            break
        if item.widget() is not None:
            item.widget().deleteLater()
        elif item.layout() is not None:
            _delete_layout(item.layout())
    layout._delete()


class QStackedLayout(QLayout):
    currentChanged = Signal(int)
    widgetRemoved = Signal(int)

    def __init__(self, parent=None):
        self._list = []
        self._index = -1
        self._mode = 0
        super().__init__(parent)

    def addWidget(self, widget):
        return self.insertWidget(len(self._list), widget)

    def insertWidget(self, index, widget):
        self.addChildWidget(widget)
        index = min(index, len(self._list))
        if index < 0:
            index = len(self._list)
        self._list.insert(index, self._hold(QWidgetItem(widget)))
        self.invalidate()
        if self._index < 0:
            self.setCurrentIndex(index)
        else:
            if index <= self._index:
                self._index += 1
            if self._mode == 0:
                widget.hide()
            widget.lower()
        return index

    def addItem(self, item):
        wid = item.widget()
        if wid is not None:
            self.addWidget(wid)

    def count(self):
        return len(self._list)

    def itemAt(self, index):
        return self._list[index] if 0 <= index < len(self._list) else None

    def _replace(self, index, item):
        self._list[index] = item

    def takeAt(self, index):
        if not 0 <= index < len(self._list):
            return None
        item = self._list.pop(index)
        if index == self._index:
            self._index = -1
            if self._list:
                self.setCurrentIndex(index - 1 if index == len(self._list) else index)
            else:
                self.currentChanged.emit(-1)
        elif index < self._index:
            self._index -= 1
        self.widgetRemoved.emit(index)
        wid = item.widget()
        if wid is not None and not wid._deleted:
            wid.hide()
        return self._taken(item)

    def widget(self, index=None):
        if index is None:
            return None
        return self._list[index].widget() if 0 <= index < len(self._list) else None

    def currentIndex(self):
        return self._index

    def currentWidget(self):
        return self._list[self._index].widget() if 0 <= self._index < len(self._list) else None

    def setCurrentWidget(self, widget):
        index = self.indexOf(widget)
        if index >= 0:
            self.setCurrentIndex(index)

    def setCurrentIndex(self, index):
        previous = self.currentWidget()
        following = self.widget(index)
        if following is None or following is previous:
            return
        owner = self.parentWidget()
        focus = owner._q_window().focusWidget() if owner is not None else None
        had_focus = focus is not None and previous is not None and previous.isAncestorOf(focus)
        if previous is not None:
            previous.clearFocus()
            if self._mode == 0:
                previous.hide()
        self._index = index
        following.raise_()
        following.show()
        if owner is not None and had_focus:
            target = following.focusWidget()
            if target is None:
                target = next((w for w in GUI.focus_chain(following._q_window())
                               if following.isAncestorOf(w) and int(w.focusPolicy()) & int(Qt.TabFocus)), following)
            target.setFocus()
        self.currentChanged.emit(index)

    def setStackingMode(self, mode):
        if int(mode) == self._mode:
            return
        self._mode = int(mode)
        if self._index < 0:
            return
        for position, item in enumerate(self._list):
            item.widget().setVisible(self._mode == 1 or position == self._index)
        if self._mode == 1:
            self.currentWidget().raise_()

    def stackingMode(self):
        return QStackedLayout.StackOne if self._mode == 0 else QStackedLayout.StackAll

    # Pages are asked directly, not through their items: a hidden page still counts.

    def sizeHint(self):
        w = h = 0
        for item in self._list:
            wid = item.widget()
            hint = wid.sizeHint()
            w = max(w, 0 if wid._policy._h == _IGNORED else hint.width())
            h = max(h, 0 if wid._policy._v == _IGNORED else hint.height())
        return QSize(w, h)

    def minimumSize(self):
        w = h = 0
        for item in self._list:
            least = widget_min_size(item.widget())
            w, h = max(w, least.width()), max(h, least.height())
        return QSize(w, h)

    def hasHeightForWidth(self):
        return any(item.hasHeightForWidth() for item in self._list)

    def heightForWidth(self, width):
        height = 0
        for item in self._list:
            height = max(height, item.widget().heightForWidth(width))
        return max(height, self.minimumSize().height())

    def setGeometry(self, rect):
        self._rect = QRect(rect)
        if self._mode == 0:
            wid = self.currentWidget()
            if wid is not None:
                wid._set_geometry(rect.x(), rect.y(), rect.width(), rect.height())
        else:
            for item in self._list:
                item.widget()._set_geometry(rect.x(), rect.y(), rect.width(), rect.height())


__all__ = ["QLayoutItem", "QSpacerItem", "QWidgetItem", "QLayout", "QBoxLayout", "QHBoxLayout", "QVBoxLayout",
           "QGridLayout", "QFormLayout", "QStackedLayout", "QLAYOUTSIZE_MAX", "geom_calc", "smart_min_size",
           "smart_max_size", "widget_min_size"]
