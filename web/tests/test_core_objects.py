"""Signals, settings and value classes as the desktop code relies on them."""

import conftest  # noqa: F401
import gc
import weakref
from concurrent.futures import Future, TimeoutError as FutureTimeout

import pytest
from PySide6.QtCore import QByteArray, QObject, QPoint, QPointF, QSettings, QSize, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QSplitter, QStackedWidget, QTabWidget, QToolBar,
                               QToolButton, QVBoxLayout, QWidget)


class Source(QObject):
    fired = Signal(int)


class Target(QObject):
    def __init__(self):
        super().__init__()
        self.seen = []

    def take(self, value):
        self.seen.append((value, self.sender()))


def test_a_deleted_receiver_no_longer_hears_the_signal(session):
    source, target = Source(), Target()
    source.fired.connect(target.take)
    source.fired.emit(1)
    target.deleteLater()
    session.pump()
    source.fired.emit(2)
    assert [value for value, _ in target.seen] == [1]


def test_sender_is_the_object_that_fired_and_only_during_the_slot(session):
    source, target = Source(), Target()
    source.fired.connect(target.take)
    source.fired.emit(7)
    assert target.seen == [(7, source)] and target.sender() is None


def test_a_method_replaced_on_the_object_after_connect_is_the_one_that_runs(session):
    source, target = Source(), Target()
    source.fired.connect(target.take)
    called = []
    target.take = lambda value: called.append(value)
    source.fired.emit(3)
    assert called == [3] and target.seen == []


def test_settings_of_a_file_are_apart_from_the_application_settings(session, tmp_path):
    one = QSettings(str(tmp_path / "one.ini"), QSettings.IniFormat)
    two = QSettings(str(tmp_path / "two.ini"), QSettings.IniFormat)
    shared = QSettings("XYplane", "XYplane")
    one.setValue("digits", 4)
    assert QSettings(str(tmp_path / "one.ini"), QSettings.IniFormat).value("digits") == 4
    assert two.value("digits") is None and shared.value("digits") is None
    assert one.fileName() == str(tmp_path / "one.ini")


def test_settings_give_back_bytes_as_bytes(session, tmp_path):
    store = QSettings(str(tmp_path / "geo.ini"), QSettings.IniFormat)
    store.setValue("window/geometry", QByteArray(b"\x00\x01geo"))
    assert bytes(store.value("window/geometry")) == b"\x00\x01geo"


def test_settings_reach_the_page_as_json_and_come_back(session):
    import json

    from xyweb import boot
    packed = boot._for_page(QByteArray(b"\x00\xffgeo"))
    assert boot._from_page(json.loads(json.dumps(packed))) == b"\x00\xffgeo"
    assert boot._for_page([1, "a"]) == [1, "a"] and boot._from_page({"a": 1}) == {"a": 1}


def test_points_and_sizes_give_tuples_and_urls_compare_by_text(session):
    assert QPoint(3, 4).toTuple() == (3, 4) and QPointF(1.5, 2.0).toTuple() == (1.5, 2.0)
    assert QSize(5, 6).toTuple() == (5, 6) and QSizeF(0.5, 6.0).toTuple() == (0.5, 6.0)
    assert QUrl("https://example.org/a") == QUrl("https://example.org/a")
    assert QUrl("https://example.org/a") != QUrl("https://example.org/b")
    assert len({QUrl("file:///c:/x"), QUrl("file:///c:/x")}) == 1


def test_window_geometry_and_state_are_kept(session):
    first = QWidget()
    first.setGeometry(40, 50, 600, 420)
    saved = first.saveGeometry()
    second = QWidget()
    assert second.restoreGeometry(saved) and second.geometry() == first.geometry()
    assert not second.restoreGeometry(QByteArray(b"junk"))
    second.setWindowState(second.windowState() | Qt.WindowMaximized)
    assert second.windowState() & Qt.WindowMaximized and second.isMaximized()


def test_a_widget_added_to_a_visible_splitter_is_shown_and_takes_its_share(session):
    window = QWidget()
    box = QVBoxLayout(window)
    split = QSplitter(Qt.Horizontal)
    split.setChildrenCollapsible(False)
    box.addWidget(split)
    left = QTabWidget()
    left.addTab(QLabel("x"), "A")
    split.addWidget(left)
    window.resize(900, 600)
    window.show()
    session.pump()
    right = QTabWidget()
    split.insertWidget(1, right)
    assert right.isVisible()
    extent = split.width()
    split.setSizes([extent // 2, extent - extent // 2])
    assert abs(left.width() - right.width()) <= split.handleWidth() + 1 and right.width() > 300


def test_grab_lays_out_a_tree_that_was_never_shown(session):
    window = QWidget()
    panel = QWidget(window)
    rows = QVBoxLayout(panel)
    first, stack = QLabel("first"), QStackedWidget()
    rows.addWidget(first)
    rows.addWidget(stack)
    pages = []
    for names in (("one",), ("two", "three")):
        page = QWidget()
        inner = QVBoxLayout(page)
        labels = [QLabel(name) for name in names]
        for label in labels:
            inner.addWidget(label)
        stack.addWidget(page)
        pages.append(labels)
    resized = []
    panel.resizeEvent = lambda event: resized.append(event.size().toTuple())
    panel.resize(300, 400)
    panel.grab()
    assert resized == [(300, 400)]
    assert first.mapTo(panel, QPoint(0, 0)).y() < stack.mapTo(panel, QPoint(0, 0)).y()
    assert stack.width() == first.width() > 250
    assert not panel.isVisible() and window.isHidden()
    stack.setCurrentIndex(1)
    panel.grab()
    two, three = pages[1]
    assert two.mapTo(panel, QPoint(0, 0)).y() < three.mapTo(panel, QPoint(0, 0)).y()


def test_image_files_give_their_size_and_resolution(session, tmp_path):
    import struct
    import zlib

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    png = tmp_path / "a.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 12, 7, 8, 6, 0, 0, 0))
                    + chunk(b"pHYs", struct.pack(">IIB", 11811, 11811, 1))
                    + chunk(b"IDAT", zlib.compress(b"\x00" * (7 * (12 * 4 + 1)))) + chunk(b"IEND", b""))
    image = QImage(str(png))
    assert (image.width(), image.height(), image.dotsPerMeterX()) == (12, 7, 11811)
    tif = tmp_path / "a.tif"
    entries = struct.pack("<HHII", 256, 4, 1, 640) + struct.pack("<HHIHH", 257, 3, 1, 480, 0)
    tif.write_bytes(b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 2) + entries + struct.pack("<I", 0))
    assert QImageReader(str(tif)).size().toTuple() == (640, 480)


def test_waiting_on_a_future_runs_the_event_loop(session):
    from xyweb import patches
    saved = Future.result
    patches._futures()
    try:
        answer = Future()
        QTimer.singleShot(20, lambda: answer.set_result("yes"))
        assert answer.result(timeout=5) == "yes"
        never = Future()
        with pytest.raises(FutureTimeout):
            never.result(timeout=0.05)
    finally:
        Future.result = saved


class Plain:
    def __init__(self):
        self.seen = []

    def take(self, value):
        self.seen.append(value)


def test_a_connection_does_not_keep_its_receiver(session):
    source = Source()
    for kind in (Target, Plain):
        receiver = kind()
        source.fired.connect(receiver.take)
        source.fired.emit(1)
        assert len(receiver.seen) == 1
        gone = weakref.ref(receiver)
        del receiver
        gc.collect()
        assert gone() is None
        source.fired.emit(2)


def test_a_connection_to_a_signal_does_not_keep_its_owner(session):
    source, relay = Source(), Source()
    heard = []
    relay.fired.connect(heard.append)
    source.fired.connect(relay.fired)
    source.fired.emit(1)
    assert heard == [1]
    assert source.fired.disconnect(relay.fired)
    source.fired.emit(2)
    assert heard == [1]
    source.fired.connect(relay.fired)
    gone = weakref.ref(relay)
    del relay
    gc.collect()
    assert gone() is None
    source.fired.emit(3)


def test_a_bound_method_disconnects_by_value(session):
    source, target = Source(), Target()
    source.fired.connect(target.take)
    assert source.fired.disconnect(target.take)
    source.fired.emit(1)
    assert target.seen == []


def test_a_single_shot_ends_with_its_receiver(session):
    target = Target()
    calls = []
    QTimer.singleShot(10, target, lambda: calls.append(target))
    gone = weakref.ref(target)
    target.deleteLater()
    del target
    session.pump()
    gc.collect()
    assert gone() is None
    session.advance(50)
    assert calls == []


def test_a_widget_the_program_drops_is_gone(session):
    def build():
        window = QWidget()
        layout = QVBoxLayout(window)
        label = QLabel("text")
        layout.addWidget(label)
        label.linkActivated.connect(lambda _url: window.close())
        window.show()
        session.pump()
        window.close()
        session.pump()
        return weakref.ref(window), weakref.ref(label)

    window, label = build()
    gc.collect()
    assert window() is None and label() is None


def test_a_closed_main_window_is_let_go_and_fills_the_page_again_when_shown(session):
    page = session.gui.screen_size()
    window = QMainWindow()
    window.show()
    session.pump()
    assert window.size() == page
    window.close()
    session.pump()
    window.show()
    session.pump()
    assert window.isVisible() and window.size() == page
    window.close()
    session.pump()
    gone = weakref.ref(window)
    del window
    gc.collect()
    assert gone() is None


class Folding(QWidget):
    """Hides its second child in the resize event when it gets narrow, as a bar that folds its parts does."""

    def __init__(self):
        super().__init__()
        self.row = QHBoxLayout(self)
        self.first, self.second = QLabel("first"), QLabel("second")
        self.row.addWidget(self.first)
        self.row.addWidget(self.second)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.second.setVisible(self.width() >= 200)


def test_showing_again_clears_a_hide_that_came_while_the_widget_was_being_shown(session):
    host = QWidget()
    outer = QVBoxLayout(host)
    bar = Folding()
    outer.addWidget(bar)
    host.resize(300, 60)
    host.show()
    session.pump()
    child = bar.second
    # The state a slot leaves when it hides the widget in the middle of its show: on screen and marked hidden.
    child._hidden = True
    assert child.isVisible() and child.isHidden()
    child.setVisible(True)
    assert child.isVisible() and not child.isHidden()


class OwnPaint(QToolButton):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawLine(0, 0, 5, 5)
        painter.end()


class OwnPaintOnTop(QToolButton):
    def paintEvent(self, event):
        super().paintEvent(event)


def test_a_button_that_paints_itself_gets_no_style_box(session):
    host = QWidget()
    host.setStyleSheet("QToolButton { background: #FF0000; border: 1px solid #00FF00; }")
    layout = QHBoxLayout(host)
    own, on_top, plain = OwnPaint(), OwnPaintOnTop(), QToolButton()
    for button in (own, on_top, plain):
        layout.addWidget(button)
    host.show()
    session.pump()
    assert "#ff0000" not in str(own._render()).lower()
    assert "#ff0000" in str(on_top._render()).lower()
    assert "#ff0000" in str(plain._render()).lower()


def test_a_running_timer_does_not_keep_its_owner(session):
    owner = QObject()
    timer = QTimer(owner)
    fired = []
    timer.timeout.connect(lambda: fired.append(1))
    timer.start(10)
    gone = weakref.ref(owner)
    del owner, timer
    gc.collect()
    assert gone() is None
    session.advance(50)
    assert fired == []


def test_a_timer_the_program_holds_keeps_firing(session):
    timer = QTimer()
    fired = []
    timer.timeout.connect(lambda: fired.append(1))
    timer.start(10)
    gc.collect()
    session.advance(35)
    assert len(fired) >= 2
    timer.stop()


def test_a_full_screen_window_covers_the_page_without_a_frame_and_comes_back(session):
    from PySide6._widget import GUI
    from PySide6.QtWidgets import QDialog
    page = session.gui.screen_size()
    dialog = QDialog()
    dialog.resize(300, 200)
    dialog.showFullScreen()
    session.pump()
    assert dialog.isFullScreen()
    assert (dialog.x(), dialog.y(), dialog.width(), dialog.height()) == (0, 0, page.width(), page.height())
    assert GUI.window_type(dialog) == "popup"
    session.send({"e": "viewport", "w": page.width() - 100, "h": page.height() - 50, "dpr": 1})
    session.pump()
    assert (dialog.width(), dialog.height()) == (page.width() - 100, page.height() - 50)
    dialog.showNormal()
    session.pump()
    assert not dialog.isFullScreen()
    assert (dialog.width(), dialog.height()) == (300, 200)
    assert GUI.window_type(dialog) == "dialog"
    session.send({"e": "viewport", "w": page.width(), "h": page.height(), "dpr": 1})
    session.pump()


def test_a_font_remembers_which_properties_were_set(session):
    from PySide6.QtGui import QFont
    assert QFont().resolveMask() == 0
    assert QFont("Consolas").resolveMask() == 0x20000
    assert QFont(["Consolas"], 10).resolveMask() == 0x20002
    assert QFont("Consolas", 10, 700).resolveMask() == 0x20032
    bold = QFont()
    bold.setBold(True)
    assert bold.resolveMask() == 0x10 and QFont(bold).resolveMask() == 0x10
    mixed = bold.resolve(QFont("Consolas", 10))
    assert (mixed.family(), mixed.pointSizeF(), mixed.bold(), mixed.resolveMask()) == ("Consolas", 10.0, True, 0x10)
    plain = QFont().resolve(QFont("Consolas", 10))
    assert (plain.family(), plain.resolveMask()) == ("Consolas", 0)
    same = QFont("Consolas", 10)
    same.setResolveMask(0)
    assert same == QFont("Consolas", 10)


def test_a_font_made_without_arguments_is_the_font_of_the_application(session):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication
    font = QFont("Consolas")
    font.setPixelSize(15)
    QApplication.setFont(font)
    made = QFont()
    assert (made.family(), made.pixelSize(), made.resolveMask()) == ("Consolas", 15, 0)


def test_only_the_properties_set_on_the_font_of_a_widget_stay_with_it(session):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
    panel = QWidget()
    label = QLabel("x")
    QVBoxLayout(panel).addWidget(label)
    bold = label.font()
    bold.setBold(True)
    label.setFont(bold)
    panel.setFont(QFont("Consolas", 14))
    assert (label.font().family(), label.font().pointSizeF(), label.font().bold()) == ("Consolas", 14.0, True)
    assert label.font().resolveMask() == 0x20012
    label.setFont(QFont())
    assert not label.font().bold() and label.font().family() == "Consolas"
    assert QApplication.font().family() != "Consolas"


def test_under_a_style_sheet_a_font_goes_down_only_to_the_children_qt_names(themed):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QLabel, QSpinBox, QTableWidget, QVBoxLayout, QWidget
    app_family = QApplication.font().family()
    panel = QWidget()
    layout = QVBoxLayout(panel)
    label, named = QLabel("x"), QLabel("y")
    named.setObjectName("qt_named")
    layout.addWidget(label)
    layout.addWidget(named)
    panel.setFont(QFont("Consolas", 14))
    assert label.font().family() == app_family
    assert named.font().family() == "Consolas"
    table = QTableWidget(2, 2)
    table.setFont(QFont("Consolas", 14))
    assert table.viewport().font().family() == "Consolas"
    assert table.horizontalHeader().font().family() == app_family
    assert table.verticalHeader().font().family() == app_family
    spin = QSpinBox()
    spin.setFont(QFont("Consolas", 14))
    assert spin.lineEdit().font().family() == "Consolas"