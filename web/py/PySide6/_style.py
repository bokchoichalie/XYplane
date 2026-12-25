"""The widget style: metrics, style hints and the drawing of item view items and header sections, with the style
sheet rules of a widget applied as Qt's style sheet style applies them. The values are those of Qt's Fusion style.
Option classes (`QStyleOption`, `QStyleOptionViewItem`, ...) carry what a style needs to draw."""

from . import _qss
from ._base import Qt, QEnum, QtBase
from ._core import QLocale, QModelIndex
from ._geom import QMargins, QPoint, QPointF, QRect, QRectF, QSize
from ._gui import QIcon, QPalette
from ._paint import QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainterPath, QPen, QPixmap
from ._widget import GUI, QWidget

_FIRST_FREE = 1 << 30

# Fusion's pixel metrics and style hints (96 dpi), by name. A name that is missing reads as 0.
_PIXEL_METRICS = {
    "PM_ButtonMargin": 6, "PM_MenuButtonIndicator": 12, "PM_DefaultFrameWidth": 1, "PM_SpinBoxFrameWidth": 3,
    "PM_ComboBoxFrameWidth": 1, "PM_MaximumDragDistance": -1, "PM_ScrollBarExtent": 14,
    "PM_ScrollBarSliderMin": 26, "PM_SliderThickness": 15, "PM_SliderLength": 15, "PM_SliderTickmarkOffset": 4,
    "PM_DockWidgetSeparatorExtent": 6, "PM_DockWidgetHandleExtent": 4, "PM_DockWidgetFrameWidth": 1,
    "PM_TabBarTabOverlap": 1, "PM_TabBarTabHSpace": 24, "PM_TabBarTabVSpace": 12, "PM_TabBarBaseHeight": 1,
    "PM_TabBarBaseOverlap": 2, "PM_ProgressBarChunkWidth": 9, "PM_SplitterWidth": 4, "PM_TitleBarHeight": 24,
    "PM_MenuScrollerHeight": 10, "PM_MenuTearoffHeight": 10, "PM_MenuBarItemSpacing": 6, "PM_IndicatorWidth": 14,
    "PM_IndicatorHeight": 14, "PM_ExclusiveIndicatorWidth": 14, "PM_ExclusiveIndicatorHeight": 14,
    "PM_MdiSubWindowFrameWidth": 4, "PM_MdiSubWindowMinimizedWidth": 196, "PM_HeaderMargin": 2,
    "PM_HeaderMarkSize": 16, "PM_HeaderGripMargin": 4, "PM_TabBarTabShiftVertical": 2,
    "PM_TabBarScrollButtonWidth": 16, "PM_ToolBarFrameWidth": 2, "PM_ToolBarHandleExtent": 9,
    "PM_ToolBarItemSpacing": 1, "PM_ToolBarItemMargin": 2, "PM_ToolBarSeparatorExtent": 6,
    "PM_ToolBarExtensionExtent": 12, "PM_SpinBoxSliderHeight": 2, "PM_ToolBarIconSize": 24,
    "PM_ListViewIconSize": 24, "PM_IconViewIconSize": 32, "PM_SmallIconSize": 16, "PM_LargeIconSize": 32,
    "PM_FocusFrameVMargin": 2, "PM_FocusFrameHMargin": 2, "PM_ToolTipLabelFrameWidth": 2,
    "PM_CheckBoxLabelSpacing": 6, "PM_TabBarIconSize": 16, "PM_SizeGripSize": 13, "PM_DockWidgetTitleMargin": 1,
    "PM_MessageBoxIconSize": 48, "PM_ButtonIconSize": 16, "PM_DockWidgetTitleBarButtonMargin": 2,
    "PM_RadioButtonLabelSpacing": 6, "PM_LayoutLeftMargin": 9, "PM_LayoutTopMargin": 9, "PM_LayoutRightMargin": 9,
    "PM_LayoutBottomMargin": 9, "PM_LayoutHorizontalSpacing": 6, "PM_LayoutVerticalSpacing": 6,
    "PM_TabBar_ScrollButtonOverlap": 1, "PM_TextCursorWidth": 1, "PM_TabCloseIndicatorWidth": 20,
    "PM_TabCloseIndicatorHeight": 20, "PM_SubMenuOverlap": -1, "PM_TreeViewIndentation": 20,
    "PM_HeaderDefaultSectionSizeHorizontal": 100, "PM_HeaderDefaultSectionSizeVertical": 30,
    "PM_TitleBarButtonIconSize": 16, "PM_TitleBarButtonSize": 19, "PM_LineEditIconSize": 16,
    "PM_LineEditIconMargin": 4,
}

_STYLE_HINTS = {
    "SH_ScrollBar_MiddleClickAbsolutePosition": 1, "SH_TabBar_SelectMouseType": 2, "SH_TabBar_Alignment": 1,
    "SH_Header_ArrowAlignment": 130, "SH_Slider_SnapToValue": 1, "SH_ProgressDialog_TextLabelAlignment": 132,
    "SH_PrintDialog_RightAlignButtons": 1, "SH_FontDialog_SelectAssociatedText": 1,
    "SH_Menu_SubMenuPopupDelay": 225, "SH_MenuBar_AltKeyNavigation": 1, "SH_ComboBox_ListMouseTracking": 1,
    "SH_Menu_MouseTracking": 1, "SH_MenuBar_MouseTracking": 1, "SH_ItemView_ChangeHighlightOnFocus": 1,
    "SH_TitleBar_NoBorder": 1, "SH_Slider_StopMouseOverSlider": 1, "SH_BlinkCursorWhenTextSelected": 1,
    "SH_GroupBox_TextLabelVerticalAlignment": 128, "SH_Menu_SloppySubMenus": 1,
    "SH_LineEdit_PasswordCharacter": 9679, "SH_ListViewExpand_SelectMouseType": 2, "SH_UnderlineShortcut": 1,
    "SH_SpinBox_KeyPressAutoRepeatRate": 75, "SH_SpinBox_ClickAutoRepeatRate": 150,
    "SH_Menu_FillScreenWithScroll": 1, "SH_ToolTipLabel_Opacity": 255, "SH_TitleBar_ModifyNotification": 1,
    "SH_Button_FocusPolicy": 11, "SH_TitleBar_AutoRaise": 1, "SH_ToolButton_PopupDelay": 600,
    "SH_FocusFrame_Mask": 1, "SH_SpinControls_DisableOnBounds": 1, "SH_Dial_BackgroundRole": 10,
    "SH_ItemView_EllipsisLocation": 2, "SH_ItemView_ShowDecorationSelected": 1, "SH_ScrollBar_ContextMenu": 1,
    "SH_Slider_AbsoluteSetButtons": 4, "SH_Slider_PageSetButtons": 1, "SH_TabBar_ElideMode": 3,
    "SH_ComboBox_PopupFrameStyle": 22, "SH_MessageBox_TextInteractionFlags": 5, "SH_Menu_SelectionWrap": 1,
    "SH_ItemView_MovementWithoutUpdatingSelection": 1, "SH_TextControl_FocusIndicatorTextCharFormat": 1,
    "SH_WizardStyle": 3, "SH_ItemView_ArrowKeysNavigateIntoChildren": 1, "SH_SpinBox_ClickAutoRepeatThreshold": 500,
    "SH_ToolBar_Movable": 1, "SH_FormLayoutFieldGrowthPolicy": 2, "SH_FormLayoutFormAlignment": 33,
    "SH_FormLayoutLabelAlignment": 1, "SH_TabBar_CloseButtonPosition": 1, "SH_DockWidget_ButtonsHaveFrame": 1,
    "SH_RequestSoftwareInputPanel": 1, "SH_Menu_SupportsSections": 1, "SH_ToolTip_WakeUpDelay": 700,
    "SH_ToolTip_FallAsleepDelay": 2000, "SH_Widget_Animate": 1, "SH_Splitter_OpaqueResize": 1,
    "SH_TabBar_ChangeCurrentDelay": 500, "SH_Menu_SubMenuUniDirectionFailCount": 1,
    "SH_Menu_SubMenuSloppySelectOtherActions": 1, "SH_Menu_SubMenuSloppyCloseTimeout": 1000,
    "SH_TitleBar_ShowToolTipsOnButtons": 1, "SH_Widget_Animation_Duration": 200, "SH_ComboBox_AllowWheelScrolling": 1,
    "SH_SpinBox_ButtonsInsideFrame": 1, "SH_SpinBox_StepModifier": 67108864, "SH_TabBar_AllowWheelScrolling": 1,
    "SH_SpinBox_SelectOnStep": 1,
}

# The style sheet properties that make an `::item` or `::section` rule a box to draw.
_BOX_PROPERTIES = ("background-color", "border-top-style", "border-right-style", "border-bottom-style",
                   "border-left-style", "padding-top", "padding-right", "padding-bottom", "padding-left",
                   "margin-top", "margin-right", "margin-bottom", "margin-left")


def _flag(name):
    return int(getattr(QStyle, name))


def _state_value(value):
    return QEnum(int(value), "", "StateFlag")


def _brush_of(value):
    if isinstance(value, QBrush):
        return value
    return QBrush(value)


def widget_palette(widget):
    """The palette of `widget` with what its style sheet sets: `color`, `background`, `selection-color`,
    `selection-background-color` and `alternate-background-color`."""
    palette = widget.palette()
    style_of = getattr(widget, "_base_style", None)
    if style_of is None:
        return palette
    rule = style_of()
    if rule.is_empty():
        return palette
    background = rule.color("background-color")
    if background is not None and background.alpha() > 0:
        for role in (QPalette.Base, QPalette.Button, QPalette.Window):
            palette.setColor(role, background)
    color = rule.color("color")
    if color is not None:
        for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text):
            palette.setColor(role, color)
    for name, role in (("selection-background-color", QPalette.Highlight),
                       ("selection-color", QPalette.HighlightedText),
                       ("alternate-background-color", QPalette.AlternateBase)):
        value = rule.color(name)
        if value is not None:
            palette.setColor(role, value)
    return palette


def has_box(rule):
    """Whether a rule draws something around its content: a background, a border, padding or a margin."""
    if rule.is_empty():
        return False
    if _qss._fill_brush(rule) is not None:
        return True
    return any(rule.insets())

class QStyleOption(QtBase):
    """What a style needs to draw one element: its rectangle, state, palette and font metrics."""

    def __init__(self, other=None, version=1, type=0):
        if isinstance(other, QStyleOption):
            self.version = other.version
            self.type = other.type
            self.state = other.state
            self.direction = other.direction
            self.rect = QRect(other.rect)
            self.palette = QPalette(other.palette)
            self.fontMetrics = other.fontMetrics
            self.styleObject = other.styleObject
        else:
            self.version = int(other) if isinstance(other, int) else version
            self.type = type
            self.state = QStyle.State_None
            self.direction = Qt.LeftToRight
            self.rect = QRect()
            self.palette = QPalette()
            self.fontMetrics = QFontMetrics(QFont())
            self.styleObject = None

    def initFrom(self, widget):
        state = _flag("State_None")
        if widget.isEnabled():
            state |= _flag("State_Enabled")
        if widget.hasFocus():
            state |= _flag("State_HasFocus")
        if widget.underMouse():
            state |= _flag("State_MouseOver")
        if widget._q_window().isActiveWindow():
            state |= _flag("State_Active")
        if widget.isWindow():
            state |= _flag("State_Window")
        self.state = _state_value(state)
        self.direction = widget.layoutDirection()
        self.rect = widget.rect()
        self.palette = widget_palette(widget)
        self.fontMetrics = widget.fontMetrics()
        self.styleObject = widget


class QStyleOptionFocusRect(QStyleOption):
    def __init__(self, other=None):
        super().__init__(other, 1, 1)
        self.backgroundColor = QColor(other.backgroundColor) if isinstance(other, QStyleOptionFocusRect) \
            else QColor()


class QStyleOptionViewItem(QStyleOption):
    """The option of one item of an item view. `rect` and the other value fields are plain attributes, so
    `option.rect.setRight(x)` changes the option."""

    def __init__(self, other=None):
        super().__init__(other, 1, 10)
        if isinstance(other, QStyleOptionViewItem):
            self.displayAlignment = other.displayAlignment
            self.decorationAlignment = other.decorationAlignment
            self.textElideMode = other.textElideMode
            self.decorationPosition = other.decorationPosition
            self.decorationSize = QSize(other.decorationSize)
            self.font = QFont(other.font)
            self.showDecorationSelected = other.showDecorationSelected
            self.features = other.features
            self.icon = other.icon
            self.text = other.text
            self.viewItemPosition = other.viewItemPosition
            self.backgroundBrush = QBrush(other.backgroundBrush)
            self.checkState = other.checkState
            self.index = other.index
            self.widget = other.widget
            self.locale = other.locale
        else:
            self.displayAlignment = Qt.AlignLeft
            self.decorationAlignment = Qt.AlignLeft
            self.textElideMode = Qt.ElideMiddle
            self.decorationPosition = QStyleOptionViewItem.Left
            self.decorationSize = QSize()
            self.font = QFont()
            self.showDecorationSelected = False
            self.features = QStyleOptionViewItem.None_
            self.icon = QIcon()
            self.text = ""
            self.viewItemPosition = QStyleOptionViewItem.Invalid
            self.backgroundBrush = QBrush()
            self.checkState = Qt.Unchecked
            self.index = QModelIndex()
            self.widget = None
            self.locale = QLocale()


class QStyleOptionHeader(QStyleOption):
    def __init__(self, other=None):
        super().__init__(other, 1, 8)
        if isinstance(other, QStyleOptionHeader):
            self.section = other.section
            self.text = other.text
            self.textAlignment = other.textAlignment
            self.icon = other.icon
            self.iconAlignment = other.iconAlignment
            self.position = other.position
            self.selectedPosition = other.selectedPosition
            self.sortIndicator = other.sortIndicator
            self.orientation = other.orientation
        else:
            self.section = 0
            self.text = ""
            self.textAlignment = Qt.AlignLeft | Qt.AlignVCenter
            self.icon = QIcon()
            self.iconAlignment = Qt.AlignLeft | Qt.AlignVCenter
            self.position = QStyleOptionHeader.Beginning
            self.selectedPosition = QStyleOptionHeader.NotAdjacent
            self.sortIndicator = QStyleOptionHeader.None_
            self.orientation = Qt.Horizontal


class QStyleOptionFrame(QStyleOption):
    def __init__(self, other=None):
        super().__init__(other, 3, 5)
        self.lineWidth = other.lineWidth if isinstance(other, QStyleOptionFrame) else 0
        self.midLineWidth = other.midLineWidth if isinstance(other, QStyleOptionFrame) else 0
        self.features = QStyleOptionFrame.None_ if not isinstance(other, QStyleOptionFrame) else other.features
        self.frameShape = QFrameNone if not isinstance(other, QStyleOptionFrame) else other.frameShape


QFrameNone = 0


class QStyle(QtBase):
    """The one style of the browser build: the values and drawing of Qt's Fusion style, with the style sheet of
    each widget on top of them. `GUI.style` holds the instance."""

    def objectName(self):
        return "fusion"

    def setObjectName(self, name):
        pass

    def name(self):
        return "fusion"

    def proxy(self):
        return self

    def baseStyle(self):
        return self

    # Polishing: the style sheet is resolved again after a property changed

    def polish(self, target):
        if isinstance(target, QWidget):
            target._restyle()
        return target

    def unpolish(self, target):
        if isinstance(target, QWidget):
            target._qss_cache = {}
            target._font_cache = None

    # Metrics and hints

    def pixelMetric(self, metric, option=None, widget=None):
        name = getattr(metric, "name", "")
        if widget is not None and hasattr(widget, "_base_style"):
            rule = widget._base_style()
            if not rule.is_empty():
                if name == "PM_DefaultFrameWidth":
                    return _frame_width(rule)
                if name in ("PM_IndicatorWidth", "PM_IndicatorHeight") and option is not None \
                        and getattr(option, "features", 0) is not None and isinstance(option, QStyleOptionViewItem):
                    pass
        return _PIXEL_METRICS.get(name, 0)

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        name = getattr(hint, "name", "")
        if widget is not None and hasattr(widget, "_base_style"):
            rule = widget._base_style()
            if name == "SH_ItemView_ShowDecorationSelected" and rule.has("show-decoration-selected"):
                return 1 if rule.raw("show-decoration-selected").strip().lower() in ("1", "true") else 0
        if name == "SH_Table_GridLineColor":
            palette = option.palette if option is not None else (
                widget_palette(widget) if widget is not None else QPalette())
            return palette.color(QPalette.Window).darker(120).rgba()
        return _STYLE_HINTS.get(name, 0)

    def standardIcon(self, icon, option=None, widget=None):
        return QIcon()

    def standardPixmap(self, pixmap, option=None, widget=None):
        return QPixmap()

    def layoutSpacing(self, control1, control2, orientation, option=None, widget=None):
        return 6

    def combinedLayoutSpacing(self, controls1, controls2, orientation, option=None, widget=None):
        return 6

    # Geometry helpers

    @staticmethod
    def visualAlignment(direction, alignment):
        alignment = int(alignment)
        if not alignment & int(Qt.AlignHorizontal_Mask):
            alignment |= int(Qt.AlignLeft)
        if not alignment & int(Qt.AlignAbsolute) and alignment & (int(Qt.AlignLeft) | int(Qt.AlignRight)):
            if int(direction) == int(Qt.RightToLeft):
                alignment ^= int(Qt.AlignLeft) | int(Qt.AlignRight)
            alignment |= int(Qt.AlignAbsolute)
        return QEnum(alignment, "", "AlignmentFlag")

    @staticmethod
    def alignedRect(direction, alignment, size, rectangle):
        alignment = int(QStyle.visualAlignment(direction, alignment))
        x, y = rectangle.x(), rectangle.y()
        w, h = size.width(), size.height()
        vcenter, bottom = int(Qt.AlignVCenter), int(Qt.AlignBottom)
        right, hcenter = int(Qt.AlignRight), int(Qt.AlignHCenter)
        if alignment & vcenter == vcenter:
            y += rectangle.height() // 2 - h // 2
        elif alignment & bottom == bottom:
            y += rectangle.height() - h
        if alignment & right == right:
            x += rectangle.width() - w
        elif alignment & hcenter == hcenter:
            x += rectangle.width() // 2 - w // 2
        return QRect(x, y, w, h)

    @staticmethod
    def visualRect(direction, boundingRect, logicalRect):
        if int(direction) == int(Qt.LeftToRight):
            return QRect(logicalRect)
        return QRect(boundingRect.left() + boundingRect.right() - logicalRect.right(), logicalRect.y(),
                     logicalRect.width(), logicalRect.height())

    @staticmethod
    def visualPos(direction, boundingRect, logicalPos):
        if int(direction) == int(Qt.LeftToRight):
            return QPoint(logicalPos)
        return QPoint(boundingRect.right() - logicalPos.x(), logicalPos.y())

    @staticmethod
    def sliderPositionFromValue(min, max, logicalValue, span, upsideDown=False):
        if span <= 0 or logicalValue < min or max <= min:
            return 0
        if logicalValue > max:
            return span if upsideDown else span
        range_ = max - min
        position = round(logicalValue - min) * span // range_ if range_ > 0 else 0
        return span - position if upsideDown else position

    @staticmethod
    def sliderValueFromPosition(min, max, position, span, upsideDown=False):
        if span <= 0 or position <= 0:
            return max if upsideDown else min
        if position >= span:
            return min if upsideDown else max
        tmp = max - min
        result = min + (position * tmp + span // 2) // span
        return max - (result - min) if upsideDown else result

    def itemTextRect(self, fm, r, flags, enabled, text):
        if not text:
            return QRect()
        flags = int(flags)
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        result = fm.boundingRect(QRect(x, y, w, h), flags, text)
        if flags & int(Qt.AlignBottom):
            result.moveBottom(y + h - 1)
        elif flags & int(Qt.AlignVCenter):
            result.moveTop(y + (h - result.height()) // 2)
        else:
            result.moveTop(y)
        if flags & int(Qt.AlignRight):
            result.moveRight(x + w - 1)
        elif flags & int(Qt.AlignHCenter):
            result.moveLeft(x + (w - result.width()) // 2)
        else:
            result.moveLeft(x)
        return result

    def itemPixmapRect(self, rect, flags, pixmap):
        size = pixmap.size()
        return QStyle.alignedRect(Qt.LeftToRight, flags, size, rect)

    def drawItemText(self, painter, rect, flags, pal, enabled, text, textRole=QPalette.NoRole):
        if not text:
            return
        saved = painter.pen()
        if int(textRole) != int(QPalette.NoRole):
            painter.setPen(QPen(pal.brush(textRole), saved.widthF()))
        if not enabled:
            painter.setPen(pal.color(QPalette.Disabled, textRole if int(textRole) != int(QPalette.NoRole)
                                     else QPalette.WindowText))
        painter.drawText(rect, int(flags), text)
        if int(textRole) != int(QPalette.NoRole):
            painter.setPen(saved)

    def drawItemPixmap(self, painter, rect, alignment, pixmap):
        target = QStyle.alignedRect(Qt.LeftToRight, alignment, pixmap.size(), rect)
        painter.drawPixmap(target, pixmap)

    def generatedIconPixmap(self, iconMode, pixmap, option):
        return pixmap

    # Sub-element rectangles

    def subElementRect(self, element, option, widget=None):
        name = getattr(element, "name", "")
        if name in ("SE_ItemViewItemText", "SE_ItemViewItemDecoration", "SE_ItemViewItemCheckIndicator",
                    "SE_ItemViewItemFocusRect"):
            if not isinstance(option, QStyleOptionViewItem):
                return QRect()
            rule = self._item_rule(option, widget)
            if has_box(rule):
                moved = QStyleOptionViewItem(option)
                moved.rect = _rect_of(_qss.content_rect(option.rect, rule))
                option = moved
            check, decoration, text = self._item_layout(option, False)
            if name == "SE_ItemViewItemCheckIndicator":
                return check
            if name == "SE_ItemViewItemDecoration":
                return decoration
            if name == "SE_ItemViewItemText":
                return text
            return self._focus_rect(option, text)
        if name == "SE_HeaderLabel":
            margin = self.pixelMetric(QStyle.PM_HeaderMargin, option, widget)
            return option.rect.adjusted(margin, margin, -margin, -margin)
        if name == "SE_HeaderArrow":
            return self._header_arrow_rect(option, widget)
        if name == "SE_FrameContents":
            width = self.pixelMetric(QStyle.PM_DefaultFrameWidth, option, widget)
            return option.rect.adjusted(width, width, -width, -width)
        return QRect(option.rect) if option is not None else QRect()

    def _focus_rect(self, option, text_rect):
        margin = self.pixelMetric(QStyle.PM_FocusFrameHMargin, option, None) + 1
        rect = QRect(text_rect)
        if not option.text:
            return rect
        return rect

    # Item view items

    @staticmethod
    def _text_size(option, wrap_width):
        """The size of the display text of an item: no wrap when `wrap_width` is None."""
        text = option.text
        fm = QFontMetrics(option.font)
        if wrap_width is None:
            lines = text.split("\n")
            width = max((fm.horizontalAdvance(line) for line in lines), default=0)
            return width, fm.height() * len(lines)
        flags = int(Qt.TextWordWrap)
        rect = fm.boundingRect(QRect(0, 0, max(1, wrap_width), 0x7FFFFF), flags, text)
        return rect.width(), rect.height()

    def _view_item_size(self, option, role, widget):
        features = int(option.features)
        if role == int(Qt.CheckStateRole):
            if features & int(QStyleOptionViewItem.HasCheckIndicator):
                return QSize(self.pixelMetric(QStyle.PM_IndicatorWidth, option, widget),
                             self.pixelMetric(QStyle.PM_IndicatorHeight, option, widget))
        elif role == int(Qt.DisplayRole):
            if features & int(QStyleOptionViewItem.HasDisplay):
                wrap = bool(features & int(QStyleOptionViewItem.WrapText))
                margin = self.pixelMetric(QStyle.PM_FocusFrameHMargin, option, widget) + 1
                bounds = option.rect
                width = None
                position = int(option.decorationPosition)
                if position in (int(QStyleOptionViewItem.Left), int(QStyleOptionViewItem.Right)):
                    if wrap and bounds.isValid():
                        width = bounds.width() - 2 * margin
                        if features & int(QStyleOptionViewItem.HasDecoration):
                            width -= option.decorationSize.width() + 2 * margin
                elif wrap:
                    width = bounds.width() - 2 * margin if bounds.isValid() else option.decorationSize.width()
                if wrap and width is not None and features & int(QStyleOptionViewItem.HasCheckIndicator):
                    width -= self.pixelMetric(QStyle.PM_IndicatorWidth) + 2 * margin
                w, h = self._text_size(option, width if wrap else None)
                return QSize(-(-w // 1) + 2 * margin, h)
        elif role == int(Qt.DecorationRole):
            if features & int(QStyleOptionViewItem.HasDecoration):
                return QSize(option.decorationSize)
        return QSize(0, 0)

    def _item_layout(self, option, size_hint, widget=None):
        """The check indicator, decoration and display rectangles of an item (Qt's viewItemLayout)."""
        widget = widget if widget is not None else option.widget
        pixmap_rect = QRect(QPoint(0, 0), self._view_item_size(option, int(Qt.DecorationRole), widget))
        text_rect = QRect(QPoint(0, 0), self._view_item_size(option, int(Qt.DisplayRole), widget))
        check_rect = QRect(QPoint(0, 0), self._view_item_size(option, int(Qt.CheckStateRole), widget))
        has_check, has_pixmap, has_text = check_rect.isValid(), pixmap_rect.isValid(), text_rect.isValid()
        has_margin = has_text or has_pixmap or has_check
        frame = self.pixelMetric(QStyle.PM_FocusFrameHMargin, option, widget) + 1 if has_margin else 0
        text_margin = frame if has_text else 0
        pixmap_margin = frame if has_pixmap else 0
        check_margin = frame if has_check else 0
        x, y = option.rect.left(), option.rect.top()
        if text_rect.height() == 0 and (not has_pixmap or not size_hint):
            text_rect.setHeight(option.fontMetrics.height())
        pm = QSize(0, 0)
        if has_pixmap:
            pm = pixmap_rect.size()
            pm.setWidth(pm.width() + 2 * pixmap_margin)
        position = int(option.decorationPosition)
        left, right = int(QStyleOptionViewItem.Left), int(QStyleOptionViewItem.Right)
        top, bottom = int(QStyleOptionViewItem.Top), int(QStyleOptionViewItem.Bottom)
        if size_hint:
            h = max(check_rect.height(), text_rect.height(), pm.height())
            if position in (left, right):
                w = text_rect.width() + pm.width()
            else:
                w = max(text_rect.width(), pm.width())
        else:
            w, h = option.rect.width(), option.rect.height()
        rtl = int(option.direction) == int(Qt.RightToLeft)
        cw = 0
        check = QRect()
        if has_check:
            cw = check_rect.width() + 2 * check_margin
            if size_hint:
                w += cw
            check = QRect(x + w - cw, y, cw, h) if rtl else QRect(x, y, cw, h)
        display = QRect()
        decoration = QRect()
        if position == top:
            if has_pixmap:
                pm.setHeight(pm.height() + pixmap_margin)
            h = text_rect.height() if size_hint else h - pm.height()
            if rtl:
                decoration = QRect(x, y, w - cw, pm.height())
                display = QRect(x, y + pm.height(), w - cw, h)
            else:
                decoration = QRect(x + cw, y, w - cw, pm.height())
                display = QRect(x + cw, y + pm.height(), w - cw, h)
        elif position == bottom:
            if has_text:
                text_rect.setHeight(text_rect.height() + text_margin)
            h = text_rect.height() + pm.height() if size_hint else h
            if rtl:
                display = QRect(x, y, w - cw, text_rect.height())
                decoration = QRect(x, y + text_rect.height(), w - cw, h - text_rect.height())
            else:
                display = QRect(x + cw, y, w - cw, text_rect.height())
                decoration = QRect(x + cw, y + text_rect.height(), w - cw, h - text_rect.height())
        elif position == left:
            if not rtl:
                decoration = QRect(x + cw, y, pm.width(), h)
                display = QRect(decoration.right() + 1, y, w - pm.width() - cw, h)
            else:
                display = QRect(x, y, w - pm.width() - cw, h)
                decoration = QRect(display.right() + 1, y, pm.width(), h)
        elif position == right:
            if not rtl:
                display = QRect(x + cw, y, w - pm.width() - cw, h)
                decoration = QRect(display.right() + 1, y, pm.width(), h)
            else:
                decoration = QRect(x, y, pm.width(), h)
                display = QRect(decoration.right() + 1, y, w - pm.width() - cw, h)
        else:
            decoration = QRect(pixmap_rect)
        if not size_hint:
            check_rect = QStyle.alignedRect(option.direction, Qt.AlignCenter, check_rect.size(), check)
            pixmap_rect = QStyle.alignedRect(option.direction, option.decorationAlignment, pixmap_rect.size(),
                                             decoration)
            if option.showDecorationSelected:
                text_rect = display
            else:
                grown = QSize(text_rect.width() + 2 * text_margin, text_rect.height())
                text_rect = QStyle.alignedRect(option.direction, option.displayAlignment, grown, display)
        else:
            check_rect, pixmap_rect, text_rect = check, decoration, display
        return check_rect, pixmap_rect, text_rect

    @staticmethod
    def _item_rule(option, widget):
        """The `::item` rule of the item `option` describes, or the empty rule."""
        if widget is None or not hasattr(widget, "_qss_classes"):
            return _qss._EMPTY
        state = int(option.state)
        states = set()
        if not state & _flag("State_Enabled"):
            states.add("disabled")
        if state & _flag("State_Selected"):
            states.add("selected")
        if state & _flag("State_MouseOver"):
            states.add("hover")
        if state & _flag("State_HasFocus"):
            states.add("focus")
        if state & _flag("State_Active"):
            states.add("active")
        if state & _flag("State_Open"):
            states.add("open")
        if state & _flag("State_Children"):
            states.add("has-children")
        if state & _flag("State_Sibling"):
            states.add("has-siblings")
        if isinstance(option, QStyleOptionViewItem):
            features = int(option.features)
            if features & int(QStyleOptionViewItem.Alternate):
                states.add("alternate")
            if features & int(QStyleOptionViewItem.HasCheckIndicator):
                states.add({int(Qt.Checked): "checked", int(Qt.PartiallyChecked): "indeterminate"}.get(
                    int(option.checkState), "unchecked"))
            position = int(option.viewItemPosition)
            if position:
                states.add({1: "first", 2: "middle", 3: "last", 4: "only-one"}[position])
        return _qss.resolve(widget, "item", frozenset(states))

    def sizeFromContents(self, contents, option, size, widget=None):
        name = getattr(contents, "name", "")
        if name == "CT_ItemViewItem" and isinstance(option, QStyleOptionViewItem):
            rule = self._item_rule(option, widget)
            boxed = has_box(rule)
            if boxed:
                inner = QStyleOptionViewItem(option)
                top, right, bottom, left = rule.insets()
                if inner.rect.isValid():
                    inner.rect = QRect(inner.rect.x(), inner.rect.y(), max(0, inner.rect.width() - int(left + right)),
                                       max(0, inner.rect.height() - int(top + bottom)))
                option = inner
            check, decoration, display = self._item_layout(option, True, widget)
            united = check.united(decoration).united(display) if False else _united(check, decoration, display)
            result = QSize(united.width(), united.height())
            if decoration.isValid() and result.height() < option.decorationSize.height():
                result.setHeight(option.decorationSize.height())
            if not rule.is_empty():
                if boxed:
                    top, right, bottom, left = rule.insets()
                    result = QSize(result.width() + int(left + right), result.height() + int(top + bottom))
                result = _adjust_size(rule, result)
            return result
        if name == "CT_HeaderSection" and isinstance(option, QStyleOptionHeader):
            return self._header_section_size(option, widget)
        return QSize(size) if size is not None else QSize()

    # Header sections

    def _header_rule(self, option, widget):
        if widget is None or not hasattr(widget, "_qss_classes"):
            return _qss._EMPTY
        state = int(option.state)
        states = set()
        if not state & _flag("State_Enabled"):
            states.add("disabled")
        if state & _flag("State_MouseOver"):
            states.add("hover")
        if state & _flag("State_Sunken"):
            states.add("pressed")
        if state & _flag("State_On"):
            states.add("checked")
        if state & _flag("State_Active"):
            states.add("active")
        if state & _flag("State_HasFocus"):
            states.add("focus")
        states.add("horizontal" if int(option.orientation) == int(Qt.Horizontal) else "vertical")
        states.add({0: "first", 1: "middle", 2: "last", 3: "only-one"}.get(int(option.position), "middle"))
        selected = int(option.selectedPosition)
        if selected == int(QStyleOptionHeader.NextAndPreviousAreSelected):
            states.update(("next-selected", "previous-selected"))
        elif selected == int(QStyleOptionHeader.NextIsSelected):
            states.add("next-selected")
        elif selected == int(QStyleOptionHeader.PreviousIsSelected):
            states.add("previous-selected")
        return _qss.resolve(widget, "section", frozenset(states))

    def _header_section_size(self, option, widget):
        margin = self.pixelMetric(QStyle.PM_HeaderMargin, option, widget)
        icon_size = self.pixelMetric(QStyle.PM_SmallIconSize, option, widget)
        fm = option.fontMetrics
        lines = option.text.split("\n") if option.text else [""]
        text_w = max(fm.horizontalAdvance(line) for line in lines)
        text_h = fm.height() * len(lines)
        has_icon = not option.icon.isNull()
        width = (icon_size + margin if has_icon else 0) + (margin if option.text else 0) + text_w + margin
        height = margin + max(icon_size, text_h) + margin
        size = QSize(width, height)
        rule = self._header_rule(option, widget)
        if not rule.is_empty():
            size = _adjust_size(rule, size)
            if has_box(rule):
                top, right, bottom, left = rule.insets()
                size = QSize(size.width() + int(left + right), size.height() + int(top + bottom))
        return size

    def _header_arrow_rect(self, option, widget):
        margin = self.pixelMetric(QStyle.PM_HeaderMargin, option, widget)
        rect = option.rect
        if int(option.orientation) == int(Qt.Horizontal):
            size = rect.height() - margin * 2
            return QRect(rect.right() - size - margin, rect.top() + margin, size, size)
        size = rect.width() - margin * 2
        return QRect(rect.left() + margin, rect.bottom() - size - margin, size, size)

    # Drawing

    def drawControl(self, element, option, painter, widget=None):
        name = getattr(element, "name", "")
        if name == "CE_ItemViewItem":
            self._draw_view_item(option, painter, widget)
        elif name == "CE_Header":
            self.drawControl(QStyle.CE_HeaderSection, option, painter, widget)
            label = QStyleOptionHeader(option)
            label.rect = self.subElementRect(QStyle.SE_HeaderLabel, option, widget)
            rule = self._header_rule(option, widget)
            if has_box(rule):
                label.rect = _rect_of(_qss.content_rect(option.rect, rule))
            self.drawControl(QStyle.CE_HeaderLabel, label, painter, widget)
            if int(option.sortIndicator) != int(QStyleOptionHeader.None_):
                arrow = QStyleOptionHeader(option)
                arrow.rect = self.subElementRect(QStyle.SE_HeaderArrow, option, widget)
                self.drawPrimitive(QStyle.PE_IndicatorHeaderArrow, arrow, painter, widget)
        elif name == "CE_HeaderSection":
            self._draw_header_section(option, painter, widget)
        elif name == "CE_HeaderLabel":
            self._draw_header_label(option, painter, widget)
        elif name == "CE_HeaderEmptyArea":
            rule = widget._base_style() if widget is not None else _qss._EMPTY
            if has_box(rule):
                _qss.draw_box(painter, option.rect, rule)
            else:
                painter.fillRect(option.rect, option.palette.brush(QPalette.Window))

    def _draw_header_section(self, option, painter, widget):
        rule = self._header_rule(option, widget) if isinstance(option, QStyleOptionHeader) else _qss._EMPTY
        if has_box(rule):
            _qss.draw_box(painter, option.rect, rule)
            return
        # Fusion: a gradient face, a shade line above a dark bottom edge, and a lighter edge between sections.
        rect = option.rect
        palette = option.palette
        button = palette.color(QPalette.Button)
        outline = palette.color(QPalette.Window).darker(140)
        horizontal = not isinstance(option, QStyleOptionHeader) or int(option.orientation) == int(Qt.Horizontal)
        side = QColor(outline.red() + (button.red() - outline.red()) * 46 // 100,
                      outline.green() + (button.green() - outline.green()) * 46 // 100,
                      outline.blue() + (button.blue() - outline.blue()) * 46 // 100)
        painter.save()
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0, button)
        gradient.setColorAt(1, button.darker(102))
        painter.fillRect(rect, QBrush(gradient))
        painter.setPen(button.darker(105))
        painter.drawLine(rect.left(), rect.bottom() - 1, rect.right(), rect.bottom() - 1)
        painter.setPen(side if horizontal else outline)
        painter.drawLine(rect.topRight(), rect.bottomRight())
        painter.setPen(outline)
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.restore()

    def _draw_header_label(self, option, painter, widget):
        rule = self._header_rule(option, widget)
        rect = QRect(option.rect)
        palette = option.palette
        enabled = bool(int(option.state) & _flag("State_Enabled"))
        icon = option.icon
        if not icon.isNull():
            size = self.pixelMetric(QStyle.PM_SmallIconSize, option, widget)
            mode = QIcon.Normal if enabled else QIcon.Disabled
            pixmap = icon.pixmap(size, size, mode)
            target = QStyle.alignedRect(option.direction, option.iconAlignment, pixmap.size(), rect)
            painter.drawPixmap(target, pixmap)
            rect.setLeft(rect.left() + pixmap.width() + self.pixelMetric(QStyle.PM_HeaderMargin, option, widget))
        if option.text:
            color = rule.color("color")
            painter.save()
            painter.setPen(color if color is not None else palette.color(
                QPalette.Normal if enabled else QPalette.Disabled, QPalette.ButtonText))
            painter.drawText(rect, int(option.textAlignment), option.text)
            painter.restore()

    def _draw_view_item(self, option, painter, widget):
        rule = self._item_rule(option, widget)
        boxed = has_box(rule)
        state = int(option.state)
        selected = bool(state & _flag("State_Selected"))
        enabled = bool(state & _flag("State_Enabled"))
        content = option
        rule_color = rule.color("color") if not rule.is_empty() else None
        if boxed:
            # A rule that draws no background leaves the selection fill to the base style.
            if not rule.has("background-color"):
                self._draw_item_panel(option, painter, widget)
            _qss.draw_box(painter, option.rect, rule)
            content = QStyleOptionViewItem(option)
            content.rect = _rect_of(_qss.content_rect(option.rect, rule))
            if option.backgroundBrush.style() != Qt.NoBrush and not rule.color("background-color"):
                content.backgroundBrush = QBrush(option.backgroundBrush)
            highlighted = rule.has("background-color")
            if selected and highlighted:
                content = QStyleOptionViewItem(content)
                content.state = _state_value(int(content.state) & ~_flag("State_Selected"))
        else:
            self._draw_item_panel(option, painter, widget)
        selected_content = selected and not (boxed and rule.has("background-color"))
        check_rect, icon_rect, text_rect = self._item_layout(content, False, widget)
        features = int(option.features)
        if features & int(QStyleOptionViewItem.HasCheckIndicator):
            check = QStyleOptionViewItem(content)
            check.rect = check_rect
            value = int(content.state) & ~_flag("State_HasFocus")
            value &= ~(_flag("State_On") | _flag("State_Off") | _flag("State_NoChange"))
            state_of = {int(Qt.Unchecked): "State_Off", int(Qt.PartiallyChecked): "State_NoChange"}
            value |= _flag(state_of.get(int(option.checkState), "State_On"))
            check.state = _state_value(value)
            self.drawPrimitive(QStyle.PE_IndicatorItemViewItemCheck, check, painter, widget)
        icon = option.icon
        if not icon.isNull():
            mode = QIcon.Normal if enabled else QIcon.Disabled
            if enabled and selected:
                mode = QIcon.Selected
            icon_state = QIcon.On if state & _flag("State_Open") else QIcon.Off
            icon.paint(painter, icon_rect, option.decorationAlignment, mode, icon_state)
        if option.text:
            palette = option.palette
            if rule_color is not None:
                pen_color = rule_color
            elif not enabled:
                pen_color = palette.color(QPalette.Disabled, QPalette.Text)
            elif selected_content:
                pen_color = palette.color(QPalette.HighlightedText)
            else:
                pen_color = palette.color(QPalette.Text)
            painter.save()
            painter.setPen(pen_color)
            if state & _flag("State_Editing"):
                painter.setPen(palette.color(QPalette.Text))
                painter.drawRect(text_rect.adjusted(0, 0, -1, -1))
            self._draw_item_text(painter, option, text_rect, widget)
            painter.restore()
        if state & _flag("State_HasFocus") and not (boxed and rule.has("outline")):
            focus = QStyleOptionFocusRect()
            focus.rect = self.subElementRect(QStyle.SE_ItemViewItemFocusRect, option, widget)
            focus.state = _state_value(state | _flag("State_KeyboardFocusChange") | _flag("State_Item"))
            focus.direction = option.direction
            focus.palette = option.palette
            focus.backgroundColor = option.palette.color(QPalette.Highlight if selected else QPalette.Window)
            self.drawPrimitive(QStyle.PE_FrameFocusRect, focus, painter, widget)

    def _draw_item_panel(self, option, painter, widget):
        """The selection and background fill of an item that has no `::item` box (PE_PanelItemViewItem)."""
        state = int(option.state)
        selected = bool(state & _flag("State_Selected"))
        painter.save()
        if option.showDecorationSelected and selected:
            painter.fillRect(option.rect, option.palette.brush(QPalette.Highlight))
        else:
            if option.backgroundBrush.style() != Qt.NoBrush:
                painter.setBrushOrigin(option.rect.topLeft())
                painter.fillRect(option.rect, option.backgroundBrush)
            if selected:
                painter.fillRect(self.subElementRect(QStyle.SE_ItemViewItemText, option, widget),
                                 option.palette.brush(QPalette.Highlight))
        painter.restore()

    def _draw_item_text(self, painter, option, rect, widget):
        margin = self.pixelMetric(QStyle.PM_FocusFrameHMargin, option, widget) + 1
        box = rect.adjusted(margin, 0, -margin, 0)
        text = option.text
        fm = QFontMetrics(option.font)
        painter.setFont(option.font)
        wrap = bool(int(option.features) & int(QStyleOptionViewItem.WrapText))
        alignment = int(QStyle.visualAlignment(option.direction, option.displayAlignment))
        if wrap:
            painter.drawText(box, alignment | int(Qt.TextWordWrap), text)
            return
        lines = text.split("\n")
        width = max(fm.horizontalAdvance(line) for line in lines)
        height = fm.height() * len(lines)
        if width > box.width() or height > box.height():
            lines = [fm.elidedText(line, option.textElideMode, box.width()) for line in lines]
            width = max(fm.horizontalAdvance(line) for line in lines)
        placed = QStyle.alignedRect(option.direction, option.displayAlignment, QSize(width, height), box)
        y = placed.y() + fm.ascent()
        for line in lines:
            painter.drawText(placed.x(), y, line)
            y += fm.height()

    def drawPrimitive(self, element, option, painter, widget=None):
        name = getattr(element, "name", "")
        if name.startswith("PE_IndicatorArrow"):
            self._draw_arrow(name[len("PE_IndicatorArrow"):], option, painter)
        elif name == "PE_PanelItemViewItem":
            if isinstance(option, QStyleOptionViewItem):
                rule = self._item_rule(option, widget)
                if has_box(rule):
                    _qss.draw_box(painter, option.rect, rule)
                else:
                    self._draw_item_panel(option, painter, widget)
        elif name == "PE_PanelItemViewRow":
            if isinstance(option, QStyleOptionViewItem):
                rule = self._item_rule(option, widget)
                state = int(option.state)
                if has_box(rule):
                    # The row is filled across the indentation too, as the real style does with
                    # show-decoration-selected.
                    selected = state & _flag("State_Selected")
                    if not selected or self.styleHint(QStyle.SH_ItemView_ShowDecorationSelected, option, widget):
                        _qss.draw_box(painter, option.rect, rule)
                    return
                if state & _flag("State_Selected") and self.styleHint(QStyle.SH_ItemView_ShowDecorationSelected,
                                                                     option, widget):
                    painter.fillRect(option.rect, option.palette.brush(QPalette.Highlight))
                elif int(option.features) & int(QStyleOptionViewItem.Alternate):
                    painter.fillRect(option.rect, option.palette.brush(QPalette.AlternateBase))
        elif name == "PE_FrameFocusRect":
            # A sheet that sets the outline of the widget takes the place of the native focus frame.
            if not (hasattr(widget, "_qss_classes") and _qss.resolve(widget).has("outline")):
                self._draw_focus_rect(option, painter)
        elif name == "PE_IndicatorItemViewItemCheck" or name == "PE_IndicatorCheckBox":
            self._draw_check(option, painter)
        elif name == "PE_IndicatorHeaderArrow":
            self._draw_header_arrow(option, painter, widget)
        elif name == "PE_IndicatorBranch":
            self._draw_branch(option, painter)

    def _draw_arrow(self, direction, option, painter):
        rect = option.rect
        if rect.width() <= 1 or rect.height() <= 1:
            return
        # Fusion: a 14 by 8 arrow scaled down to the rectangle and never longer than 8 px, in the text colour.
        size = min(8, rect.width(), rect.height())
        long_side, short_side = float(size), float(8 * size // 14)
        w, h = (long_side, short_side) if direction in ("Up", "Down") else (short_side, long_side)
        x = rect.x() + (rect.width() - w) / 2.0
        y = rect.y() + (rect.height() - h) / 2.0
        if direction == "Down":
            points = [(x, y), (x + w, y), (x + w / 2.0, y + h)]
        elif direction == "Up":
            points = [(x, y + h), (x + w, y + h), (x + w / 2.0, y)]
        elif direction == "Right":
            points = [(x, y), (x, y + h), (x + w, y + h / 2.0)]
        else:
            points = [(x + w, y), (x + w, y + h), (x, y + h / 2.0)]
        from ._geom import QPolygonF
        color = QColor(option.palette.color(QPalette.WindowText))
        color.setAlpha(160)
        painter.save()
        painter.setRenderHint(painter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([QPointF(px, py) for px, py in points]))
        painter.restore()

    def _draw_focus_rect(self, option, painter):
        state = int(option.state)
        if not state & _flag("State_KeyboardFocusChange"):
            return
        rect = option.rect
        highlight = option.palette.color(QPalette.Highlight)
        painter.save()
        painter.setRenderHint(painter.Antialiasing, True)
        painter.translate(0.5, 0.5)
        pen = QPen(highlight.darker(125))
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 1, 1)
        painter.restore()

    def _draw_check(self, option, painter):
        state = int(option.state)
        palette = option.palette
        mark = 1 if state & _flag("State_NoChange") else 2 if state & _flag("State_On") else 0
        text = palette.color(QPalette.Text) if state & _flag("State_Enabled") \
            else palette.color(QPalette.Disabled, QPalette.Text)
        draw_fusion_indicator(painter, option.rect, palette, mark, text,
                              sunken=bool(state & _flag("State_Sunken")),
                              focus=bool(state & _flag("State_HasFocus") and state & _flag("State_KeyboardFocusChange")))

    def _draw_header_arrow(self, option, painter, widget):
        rect = option.rect
        up = int(option.sortIndicator) == int(QStyleOptionHeader.SortUp)
        arrow = QStyleOption(option)
        arrow.rect = rect
        self._draw_arrow("Up" if up else "Down", arrow, painter)

    def _draw_branch(self, option, painter):
        state = int(option.state)
        if not state & _flag("State_Children"):
            return
        self._draw_arrow("Down" if state & _flag("State_Open") else "Right", option, painter)


def _merged(a, b, factor):
    """Fusion's mix of two colours. Each part is cut to a whole number before the sum."""
    return QColor(*(pa * factor // 100 + pb * (100 - factor) // 100
                    for pa, pb in ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue()))))


def draw_fusion_indicator(painter, rect, palette, mark, text, radio=False, sunken=False, focus=False):
    """The check box or the radio button of the Fusion style in `rect`. `mark` is 0 (not set), 1 (partly set) or
    2 (set); `text` is the colour the mark comes from."""
    base = palette.color(QPalette.Base)
    pressed = _merged(base, palette.color(QPalette.WindowText), 85)
    ring = palette.color(QPalette.Highlight).darker(125)
    if ring.value() > 160:
        ring.setHsl(ring.hue(), ring.saturation(), 160)
    ink = QColor(text.darker(120))
    painter.save()
    painter.setRenderHint(painter.Antialiasing, True)
    if radio:
        centre = QPointF(rect.center().x() + 1, rect.center().y() + 1)
        radius = (rect.width() + (rect.width() + 1) % 2) / 2.0 - 1
        circle = QPainterPath()
        circle.addEllipse(centre, radius, radius)
        painter.setBrush(QBrush(pressed if sunken else base))
        painter.setPen(QPen(ring if focus else palette.color(QPalette.Window).darker(150)))
        painter.drawPath(circle)
        if mark:
            dot = QPainterPath()
            dot.addEllipse(centre, radius / 2.32, radius / 2.32)
            ink.setAlpha(200)
            painter.setPen(QPen(ink))
            ink.setAlpha(180)
            painter.setBrush(QBrush(ink))
            painter.drawPath(dot)
        painter.restore()
        return
    painter.translate(0.5, 0.5)
    box = rect.adjusted(0, 0, -1, -1)

    def down(first, last):
        gradient = QLinearGradient(QPointF(box.topLeft()), QPointF(box.bottomLeft()))
        gradient.setColorAt(0, first)
        if last is None:
            gradient.setColorAt(0.15, base)
            last = base
        gradient.setColorAt(1, last)
        return QBrush(gradient)

    painter.setBrush(QBrush(pressed) if sunken else down(base.darker(115), None))
    painter.setPen(QPen(ring if focus else palette.color(QPalette.Window).darker(140).lighter(110)))
    painter.drawRect(box)
    side = box.height()
    pad = 1 + box.width() * 0.13
    if mark == 1:
        light, dark = QColor(ink), QColor(ink)
        light.setAlpha(80)
        dark.setAlpha(140)
        ink.setAlpha(180)
        painter.setPen(QPen(ink, 1))
        painter.setBrush(down(light, dark))
        painter.drawRect(box.adjusted(int(pad), int(pad), -int(pad), -int(pad)))
    elif mark == 2:
        ink.setAlpha(210)
        painter.translate(-0.8, 0.5)
        painter.setPen(QPen(ink, min(max(1.5, 0.13 * side), 0.20 * side)))
        painter.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(box.x() + pad + side * 0.11, box.y() + side * 0.47)
        path.lineTo(box.x() + side * 0.5, box.y() + side - pad)
        path.lineTo(box.x() + side - pad, box.y() + pad)
        painter.drawPath(path)
    painter.restore()


class QCommonStyle(QStyle):
    pass


class QProxyStyle(QStyle):
    """A style that forwards to the one style there is; subclasses override what they change."""

    def __init__(self, style=None):
        self._base = style if isinstance(style, QStyle) else None

    def baseStyle(self):
        return self._base if self._base is not None else GUI.style


class QStyleFactory(QtBase):
    @staticmethod
    def keys():
        return ["Windows", "Fusion"]

    @staticmethod
    def create(key):
        if str(key).lower() in ("fusion", "windows"):
            return GUI.style
        return None


def _frame_width(rule):
    for side in ("left", "top", "right", "bottom"):
        if rule.has(f"border-{side}-style") or rule.has(f"border-{side}-width"):
            return int(rule.border_widths()[3])
    return _PIXEL_METRICS["PM_DefaultFrameWidth"]


def _rect_of(rectf):
    return QRect(int(round(rectf.x())), int(round(rectf.y())), int(round(rectf.width())),
                 int(round(rectf.height())))


def _united(*rects):
    result = QRect()
    for rect in rects:
        if rect.isValid() or not rect.isNull():
            result = rect if result.isNull() else result.united(rect)
    return result


def _adjust_size(rule, size):
    """The size after the rule's `width`, `height`, `min-*` and `max-*` properties."""
    w, h = size.width(), size.height()
    width, height = rule.width, rule.height
    if width is not None:
        w = int(width)
    if height is not None:
        h = int(height)
    if rule.min_width is not None:
        w = max(w, int(rule.min_width))
    if rule.min_height is not None:
        h = max(h, int(rule.min_height))
    if rule.max_width is not None:
        w = min(w, int(rule.max_width))
    if rule.max_height is not None:
        h = min(h, int(rule.max_height))
    return QSize(w, h)


GUI.style = QStyle()

__all__ = ["QStyle", "QStyleOption", "QStyleOptionViewItem", "QStyleOptionHeader", "QStyleOptionFocusRect",
           "QStyleOptionFrame", "QStyleFactory", "QProxyStyle", "QCommonStyle"]
