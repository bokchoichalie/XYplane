"""Files dropped on the page from outside arrive as a Qt drop of local files."""

from pathlib import Path

from PySide6.QtWidgets import QVBoxLayout, QWidget


class Target(QWidget):
    def __init__(self, accept, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.accept = accept
        self.seen = []
        self.dropped = []

    def dragEnterEvent(self, event):
        self.seen.append("enter")
        if self.accept and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.seen.append("leave")

    def dropEvent(self, event):
        self.seen.append("drop")
        self.dropped = [url.toLocalFile() for url in event.mimeData().urls()]
        event.acceptProposedAction()


def window_with_child(outer_accepts, inner_accepts):
    outer = Target(outer_accepts)
    outer.resize(300, 200)
    layout = QVBoxLayout(outer)
    inner = Target(inner_accepts, outer)
    layout.addWidget(inner)
    outer.show()
    return outer, inner


def drop(session, widget, *entries):
    x, y = session.center(widget)
    session.send({"e": "drop-files", "x": x, "y": y, "files": list(entries)})


def test_the_widget_below_gets_the_files(session):
    outer, inner = window_with_child(True, True)
    session.pump()
    entry = session.host.register_file("data.csv", b"a,b\n1,2\n")
    drop(session, inner, entry)
    assert inner.seen == ["enter", "drop"] and outer.seen == []
    assert [Path(p).name for p in inner.dropped] == ["data.csv"]
    assert Path(inner.dropped[0]).read_bytes() == b"a,b\n1,2\n"


def test_a_parent_takes_what_the_child_refuses(session):
    outer, inner = window_with_child(True, False)
    session.pump()
    drop(session, inner, session.host.register_file("one.xyp", b"1"), session.host.register_file("two.xyp", b"22"))
    assert inner.seen == ["enter", "leave"]
    assert outer.seen == ["enter", "drop"]
    assert [Path(p).name for p in outer.dropped] == ["one.xyp", "two.xyp"]


def test_nobody_accepts(session):
    outer, inner = window_with_child(False, False)
    session.pump()
    drop(session, inner, session.host.register_file("x.bin", b"0"))
    assert "drop" not in inner.seen + outer.seen
